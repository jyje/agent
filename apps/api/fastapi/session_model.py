"""Direct-mode model discovery and isolated short-lived device grants."""

import asyncio
import logging
import os
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver

from agent_workbench_core import FakeLLM, build_chat_agent
from .auth import require_principal
from .device_models import Codex, Copilot, DeviceModel
from .device_store import device_directory, write_private

chat_memory: BaseCheckpointSaver = InMemorySaver()
router = APIRouter(prefix="/providers")
BASE = {
    "openai": "https://api.openai.com/v1",
    "nim": "https://integrate.api.nvidia.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
}
ANTHROPIC_VERSION = "2023-06-01"
OPENAI_MODEL = "gpt-5-mini"


def set_chat_checkpointer(checkpointer: BaseCheckpointSaver | None) -> None:
    global chat_memory
    chat_memory = checkpointer if checkpointer is not None else InMemorySaver()


def check_key(provider, key):
    if (
        not key
        or not key.isascii()
        or not key.isprintable()
        or (provider == "openai" and not key.startswith("sk-"))
        or (provider == "anthropic" and not key.startswith("sk-ant-"))
    ):
        raise HTTPException(422, "Check your API key in Settings.")


def selectable(provider, name):
    if not re.fullmatch(r"[a-zA-Z0-9._:/+-]{1,200}", name):
        return False
    if provider == "openai" and not name.startswith(("gpt-", "o1", "o3", "o4", "ft:")):
        return False
    if provider == "anthropic" and not name.startswith("claude-"):
        return False
    return not re.search(
        "embedding|embedqa|rerank|whisper|tts|audio|image-|realtime|transcribe|moderation|dall-e|deep-research",
        name,
        re.I,
    )


def effort_levels(provider: str | None, name: str) -> list[str]:
    """Reasoning effort levels the model declares in its LangChain profile, or none."""
    if provider not in {"openai", "anthropic"} or not name or not selectable(provider, name):
        return []
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        model: BaseChatModel = ChatAnthropic(model=name, api_key="sk-ant-profile")
    else:
        from langchain_openai import ChatOpenAI

        model = ChatOpenAI(model=name, api_key="profile")
    levels = (model.profile or {}).get("reasoning_effort_levels") or []
    return [level for level in levels if isinstance(level, str)]


@router.get("/{provider}/efforts")
async def efforts(provider: str, model: str = "") -> dict[str, list[str]]:
    """Effort choices for the prompt menu. Empty when the model has no effort setting."""
    return {"levels": effort_levels(provider, model)}


@router.post("/{provider}/models")
async def discover(provider: Literal["openai", "nim", "anthropic"], request: Request):
    await require_principal(request, getattr(request.app.state, "store", None))
    key = request.headers.get("x-orbit-key", "").strip()
    check_key(provider, key)
    headers = (
        {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
        if provider == "anthropic"
        else {"Authorization": f"Bearer {key}"}
    )
    params = {"limit": 1000} if provider == "anthropic" else None
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            result = await client.get(BASE[provider] + "/models", headers=headers, params=params)
            result.raise_for_status()
            return {
                m["id"]: m.get("display_name") or m["id"]
                for m in result.json()["data"]
                if selectable(provider, m["id"])
            }
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Model discovery failed. Check your key and access.") from None


@dataclass
class Grant:
    provider: str
    backend: Codex | Copilot | None = None
    models: dict = field(default_factory=dict)
    task: asyncio.Task | None = None
    directory: Path | None = None
    error: str | None = None
    owner: str | None = None


grants: dict[str, Grant] = {}


def check_grant_owner(grant: Grant, owner: str) -> bool:
    if grant.owner is None:
        grant.owner = owner
        return True
    return grant.owner == owner


async def github_login():
    client_id = os.getenv("GITHUB_COPILOT_CLIENT_ID")
    if not client_id:
        raise HTTPException(503, "Set GITHUB_COPILOT_CLIENT_ID and enable GitHub device flow.")
    async with httpx.AsyncClient(headers={"Accept": "application/json"}) as client:
        res = await client.post(
            "https://github.com/login/device/code", data={"client_id": client_id}
        )
        res.raise_for_status()
        return res.json()


async def github_authorize(data, directory=None):
    interval = max(5, int(data.get("interval", 5)))
    async with httpx.AsyncClient(headers={"Accept": "application/json"}) as client:
        while True:
            await asyncio.sleep(interval)
            res = await client.post(
                "https://github.com/login/oauth/access_token",
                data={
                    "client_id": os.environ["GITHUB_COPILOT_CLIENT_ID"],
                    "device_code": data["device_code"],
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                },
            )
            res.raise_for_status()
            payload = res.json()
            if token := payload.get("access_token"):
                if directory:
                    write_private(directory / "oauth", token.encode())
                return Copilot(token)
            if payload.get("error") == "slow_down":
                interval += 5
            elif payload.get("error") != "authorization_pending":
                raise RuntimeError("GitHub login failed")


async def finish_login(handle, grant, data):
    stage = "device authorization"
    try:
        async with asyncio.timeout(min(900, int(data.get("expires_in", 900)))):
            if not data.get("restored"):
                if grant.backend is not None:
                    await grant.backend.authorize()
                    if grant.directory:
                        grant.backend.save()
                elif grant.directory:
                    grant.backend = await github_authorize(data, grant.directory)
                else:
                    grant.backend = await github_authorize(data)
            stage = "model discovery"
            catalog = await grant.backend.models()
            if not catalog:
                raise LookupError("No accessible models")
            grant.models = catalog
        await asyncio.sleep(3600)
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "%s %s failed (%s)", grant.provider, stage, type(exc).__name__
        )
        if isinstance(exc, TimeoutError):
            grant.error = f"Timed out during {stage}."
        elif isinstance(exc, PermissionError):
            grant.error = "The SDK could not load this device login. Sign in again."
        elif isinstance(exc, LookupError):
            grant.error = "The provider returned no available chat models."
        elif stage == "model discovery":
            grant.error = "Model discovery failed. Check your subscription and retry."
        else:
            grant.error = "Device authorization failed. Check the approval and retry."
        # Retain a sanitized failure until the browser has observed it.
        await asyncio.sleep(60)
    finally:
        grants.pop(handle, None)
        if grant.backend:
            await grant.backend.close()


async def disconnect(handle):
    if grant := grants.pop(handle, None):
        grant.task.cancel()
        await asyncio.gather(grant.task, return_exceptions=True)


@router.post("/{provider}/device")
async def device(
    provider: Literal["codex", "copilot"],
    response: Response,
    request: Request,
    restore: bool = False,
):
    principal = await require_principal(request, getattr(request.app.state, "store", None))
    if len(grants) >= 8:
        raise HTTPException(429, "Too many pending connections")
    directory = device_directory(request, provider, user=principal.user)
    if restore and not directory:
        raise HTTPException(403, "Local login required.")
    grant_owner = None if (directory is not None and principal.owner == "default") else principal.owner
    grant = Grant(provider, directory=directory, owner=grant_owner)
    data = {}
    try:
        async with asyncio.timeout(35):
            if provider == "codex":
                grant.backend = Codex(directory) if directory else Codex()
            elif not os.getenv("GITHUB_COPILOT_CLIENT_ID"):
                grant.backend = Copilot(directory=directory) if directory else Copilot()
            if restore:
                if grant.backend:
                    if not await grant.backend.restore():
                        await grant.backend.close()
                        return {"available": False}
                else:
                    path = directory / "oauth"
                    if not path.is_file() or path.is_symlink():
                        return {"available": False}
                    grant.backend = Copilot(path.read_text())
                data = {"restored": True, "expires_in": 60}
            else:
                if grant.backend:
                    url, code = await grant.backend.login()
                else:
                    data = await github_login()
                    url, code = data["verification_uri"], data["user_code"]
                parsed = urlparse(url)
                if parsed.scheme != "https" or parsed.hostname not in {
                    "github.com",
                    "auth.openai.com",
                    "chatgpt.com",
                }:
                    raise ValueError("Unexpected verification host")
    except HTTPException:
        raise
    except Exception:
        if grant.backend:
            await grant.backend.close()
        raise HTTPException(
            502, "Device sign-in unavailable. Check CLI installation and network."
        ) from None
    handle = secrets.token_urlsafe(32)
    grants[handle] = grant
    grant.task = asyncio.create_task(finish_login(handle, grant, data))
    response.headers["Cache-Control"] = "no-store"
    if restore:
        return {"handle": handle, "available": True}
    return {"handle": handle, "url": url, "code": code}


@router.post("/device/status")
async def device_status(request: Request):
    principal = await require_principal(request, getattr(request.app.state, "store", None))
    handle = request.headers.get("x-orbit-key")
    grant = grants.get(handle)
    if not grant or not check_grant_owner(grant, principal.owner):
        raise HTTPException(410, "Connection expired or denied. Sign in again.")
    if grant.error:
        detail = grant.error
        await disconnect(handle)
        raise HTTPException(409, detail)
    return grant.models


@router.post("/device/disconnect")
async def stop_device(request: Request):
    principal = await require_principal(request, getattr(request.app.state, "store", None))
    handle = request.headers.get("x-orbit-key")
    grant = grants.get(handle)
    if grant and check_grant_owner(grant, principal.owner):
        await disconnect(handle)
    return {"ok": True}


def selected_model(
    request: Request, remote: bool, owner: str = "default"
) -> BaseChatModel | None:
    provider = request.headers.get("x-orbit-provider")
    key = request.headers.get("x-orbit-key", "").strip()
    name = request.headers.get("x-orbit-model", "")
    if not provider and not key:
        return None
    if provider == "none" and not key:
        return None
    if remote:
        raise HTTPException(
            409, "This deployment manages its model in Aegra. Select Server default."
        )
    if provider == "fake" and not key:
        return FakeLLM(latency=0.6)
    if provider in {"codex", "copilot"}:
        grant = grants.get(key)
        if (
            not grant
            or not check_grant_owner(grant, owner)
            or grant.provider != provider
            or name not in grant.models
        ):
            raise HTTPException(403, "Reconnect the selected account in Settings.")
        return DeviceModel(backend=grant.backend, model_name=name)
    if provider not in BASE:
        raise HTTPException(422, "Unknown provider")
    check_key(provider, key)
    name = name or (OPENAI_MODEL if provider == "openai" else "")
    if not selectable(provider, name):
        raise HTTPException(422, "Select a chat model.")
    effort = request.headers.get("x-orbit-effort", "").strip()
    if effort and effort not in effort_levels(provider, name):
        raise HTTPException(422, "This model does not support that reasoning effort.")
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        options = {"reasoning_effort": effort} if effort else {}
        return ChatAnthropic(
            model=name, api_key=key, max_retries=1, timeout=90, max_tokens=8192, **options
        )
    from langchain_openai import ChatOpenAI

    options = (
        {"reasoning_effort": effort}
        if effort
        else {"reasoning_effort": "minimal"} if name == OPENAI_MODEL else {}
    )
    return ChatOpenAI(
        model=name,
        api_key=key,
        base_url=BASE[provider],
        **options,
        max_retries=1,
        timeout=90,
        use_responses_api=provider == "openai" and "codex" in name,
    )


def model_label(model: BaseChatModel | None) -> str | None:
    if model is None:
        return None
    if isinstance(model, FakeLLM):
        return "FakeLLM"
    # ChatAnthropic names its model field `model`; OpenAI and device models use `model_name`.
    return getattr(model, "model_name", None) or getattr(model, "model", None)


def session_agent(model: BaseChatModel):
    return build_chat_agent(model, checkpointer=chat_memory)
