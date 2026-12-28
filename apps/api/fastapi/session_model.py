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
from pydantic import BaseModel

from agent_workbench_core import (
    DISCOVERY_DEPTH_HEADER,
    MAX_DISCOVERY_DEPTH,
    DiscoveryCache,
    FakeLLM,
    ProviderSettings,
    ProviderSpec,
    build_chat_agent,
    compute_config_hash,
    discover_provider_models,
    load_provider_specs,
    merge_provider_catalogs,
    normalize_model_id as _normalize_model_id,
    selectable_model as selectable,
    valid_model_id,
)
from .auth import Principal, ensure_browser_principal, require_principal
from .device_models import Codex, Copilot, DeviceModel, IncompatibleCLI
from .device_store import agent_header, device_directory, write_private
from .provider_store import (
    DEFAULT_BASE_URLS,
    ProviderType,
    SavedProvider,
    create_provider,
    delete_provider,
    get_provider,
    load_providers,
    update_provider,
)

chat_memory: BaseCheckpointSaver = InMemorySaver()
router = APIRouter(prefix="/providers")
BASE = {
    "openai": DEFAULT_BASE_URLS["openai"],
    "nim": "https://integrate.api.nvidia.com/v1",
    "anthropic": DEFAULT_BASE_URLS["anthropic"],
    "gemini": DEFAULT_BASE_URLS["gemini"],
}
ANTHROPIC_VERSION = "2023-06-01"
OPENAI_MODEL = "gpt-5-mini"


def set_chat_checkpointer(checkpointer: BaseCheckpointSaver | None) -> None:
    global chat_memory
    chat_memory = checkpointer if checkpointer is not None else InMemorySaver()


def check_key(provider: str, key: str, custom_base: bool = False):
    if (
        not key
        or not key.isascii()
        or not key.isprintable()
        or (not custom_base and provider == "openai" and not key.startswith("sk-"))
        or (not custom_base and provider == "anthropic" and not key.startswith("sk-ant-"))
    ):
        raise HTTPException(422, "Check your API key in Settings.")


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


def _user_from_owner(owner: str) -> str | None:
    if owner.startswith("user:"):
        return owner[len("user:") :]
    return None


@router.get("/{provider}/efforts")
async def efforts(provider: str, request: Request, model: str = "") -> dict[str, list[str]]:
    """Effort choices for the prompt menu. Empty when the model has no effort setting."""
    resolved = provider
    if provider.startswith("prov_"):
        principal = await require_principal(request, getattr(request.app.state, "store", None))
        saved = get_provider(provider, user=principal.user)
        resolved = saved.type if saved else ""
    return {"levels": effort_levels(resolved, model)}


async def _discover_models(
    provider: str, key: str, base_url: str, *, custom_base: bool = False
) -> dict[str, str]:
    check_key(provider, key, custom_base=custom_base)
    headers = (
        {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
        if provider == "anthropic"
        else {"Authorization": f"Bearer {key}"}
    )
    params = {"limit": 1000} if provider == "anthropic" else None
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            result = await client.get(
                base_url.rstrip("/") + "/models", headers=headers, params=params
            )
            result.raise_for_status()
            payload = result.json()
            entries = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(entries, list):
                raise ValueError("Unexpected models payload")
            discovered: dict[str, str] = {}
            for m in entries:
                if not isinstance(m, dict) or not isinstance(m.get("id"), str):
                    continue
                model_id = _normalize_model_id(provider, m["id"])
                if not selectable(provider, model_id, custom_base=custom_base):
                    continue
                display = m.get("display_name")
                discovered[model_id] = display if isinstance(display, str) and display else model_id
            return discovered
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Model discovery failed. Check your key and access.") from None


class SavedProviderCreate(BaseModel):
    type: ProviderType
    name: str
    api_key: str
    base_url: str | None = None
    enabled: bool = True
    models: list[str] | None = None
    discovery_enabled: bool = True


class SavedProviderUpdate(ProviderSettings):
    name: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    enabled: bool | None = None


# Providers that a server can take from its environment.
SERVER_PROVIDERS = {*DEFAULT_BASE_URLS, "nim", "openrouter", "litellm", "openai-compatible", "anthropic-compatible"}


async def user_settings(request: Request, principal: Principal) -> dict[str, ProviderSettings]:
    """The user's discovery settings by provider ID. They go over the server's initial values."""
    store = getattr(request.app.state, "store", None)
    return await store.provider_settings(principal.owner) if store is not None else {}


async def save_user_settings(
    request: Request, response: Response, principal: Principal, provider_id: str, change: ProviderSettings
) -> Principal:
    store = getattr(request.app.state, "store", None)
    if store is None:
        raise HTTPException(503, "Provider settings need a durable store.")
    principal = ensure_browser_principal(request, response, principal)
    await store.save_provider_settings(principal.owner, provider_id, change)
    return principal


def public_saved(saved: SavedProvider, settings: ProviderSettings | None) -> dict[str, object]:
    return {**saved.with_settings(settings).public(), "customized": settings is not None}


@router.patch("/settings/{provider_id}")
async def patch_provider_settings(
    provider_id: str, change: ProviderSettings, request: Request, response: Response
) -> dict[str, object]:
    """Change the signed-in user's discovery settings. A null goes back to the server's initial value."""
    principal = await require_principal(request, getattr(request.app.state, "store", None))
    if provider_id not in SERVER_PROVIDERS and get_provider(provider_id, user=principal.user) is None:
        raise HTTPException(404, "Provider not found.")
    principal = await save_user_settings(request, response, principal, provider_id, change)
    saved = (await user_settings(request, principal)).get(provider_id)
    return {**(saved or ProviderSettings()).model_dump(), "customized": saved is not None}


@router.get("/saved")
async def list_saved_providers(request: Request) -> list[dict[str, object]]:
    principal = await require_principal(request, getattr(request.app.state, "store", None))
    settings = await user_settings(request, principal)
    return [public_saved(item, settings.get(item.id)) for item in load_providers(user=principal.user)]


@router.post("/saved")
async def create_saved_provider(
    body: SavedProviderCreate, request: Request
) -> dict[str, object]:
    principal = await require_principal(request, getattr(request.app.state, "store", None))
    custom_base = bool(
        body.base_url and body.base_url.strip().rstrip("/") != DEFAULT_BASE_URLS[body.type]
    )
    check_key(body.type, body.api_key.strip(), custom_base=custom_base)
    entry = create_provider(
        provider_type=body.type,
        name=body.name,
        api_key=body.api_key,
        base_url=body.base_url,
        enabled=body.enabled,
        models=body.models,
        discovery_enabled=body.discovery_enabled,
        user=principal.user,
    )
    return public_saved(entry, None)


@router.patch("/saved/{provider_id}")
async def patch_saved_provider(
    provider_id: str, body: SavedProviderUpdate, request: Request, response: Response
) -> dict[str, object]:
    principal = await require_principal(request, getattr(request.app.state, "store", None))
    existing = get_provider(provider_id, user=principal.user)
    if existing is None:
        raise HTTPException(404, "Provider not found.")
    next_base = (
        body.base_url.strip().rstrip("/")
        if body.base_url is not None and body.base_url.strip()
        else existing.base_url
    )
    custom_base = next_base != DEFAULT_BASE_URLS[existing.type]
    if body.api_key is not None and body.api_key.strip():
        check_key(existing.type, body.api_key.strip(), custom_base=custom_base)
    entry = update_provider(
        provider_id,
        name=body.name,
        base_url=body.base_url,
        api_key=body.api_key,
        enabled=body.enabled,
        user=principal.user,
    )
    changed = body.model_dump(include=body.model_fields_set & set(ProviderSettings.model_fields))
    if changed:
        principal = await save_user_settings(
            request, response, principal, provider_id, ProviderSettings(**changed)
        )
    return public_saved(entry, (await user_settings(request, principal)).get(provider_id))


@router.delete("/saved/{provider_id}")
async def remove_saved_provider(provider_id: str, request: Request) -> dict[str, bool]:
    store = getattr(request.app.state, "store", None)
    principal = await require_principal(request, store)
    delete_provider(provider_id, user=principal.user)
    if store is not None:
        await store.save_provider_settings(
            principal.owner, provider_id, ProviderSettings(discovery_enabled=None, models=None)
        )
    return {"ok": True}


@router.post("/saved/{provider_id}/models")
async def discover_saved_provider(provider_id: str, request: Request) -> dict[str, str]:
    principal = await require_principal(request, getattr(request.app.state, "store", None))
    saved = get_provider(provider_id, user=principal.user)
    if saved is None:
        raise HTTPException(404, "Provider not found.")
    saved = saved.with_settings((await user_settings(request, principal)).get(provider_id))
    custom_base = saved.base_url.rstrip("/") != DEFAULT_BASE_URLS[saved.type]
    # The provider's own list comes first, then the models added by hand.
    merged: dict[str, str] = {}
    if saved.discovery_enabled:
        merged = await _discover_models(
            saved.type, saved.api_key, saved.base_url, custom_base=custom_base
        )
    for model_id in saved.models:
        if valid_model_id(model_id):
            merged.setdefault(model_id, model_id)
    return merged


@router.post("/{provider}/models")
async def discover(
    provider: Literal["openai", "nim", "anthropic", "gemini"], request: Request
):
    await require_principal(request, getattr(request.app.state, "store", None))
    key = agent_header(request, "key").strip()
    return await _discover_models(provider, key, BASE[provider])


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
        elif isinstance(exc, IncompatibleCLI):
            grant.error = str(exc)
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
    handle = agent_header(request, "key") or None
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
    handle = agent_header(request, "key") or None
    grant = grants.get(handle)
    if grant and check_grant_owner(grant, principal.owner):
        await disconnect(handle)
    return {"ok": True}


_catalog_cache = DiscoveryCache(ttl_seconds=300.0)


@router.get("/catalog")
async def provider_catalog(request: Request) -> dict[str, object]:
    """Return all configured providers (static + discovered union by config_hash).

    In remote mode, merges local and remote Aegra catalogs when (id, config_hash)
    matches, keeping divergent configs separate and stopping recursion at depth 1.
    Never exposes API keys.
    """
    store = getattr(request.app.state, "store", None)
    principal = await require_principal(request, store)
    raw_depth = request.headers.get(DISCOVERY_DEPTH_HEADER, "0").strip()
    try:
        incoming_depth = max(0, int(raw_depth))
    except ValueError:
        incoming_depth = MAX_DISCOVERY_DEPTH + 1

    if incoming_depth > MAX_DISCOVERY_DEPTH:
        return {
            "providers": [],
            "depth": incoming_depth,
            "max_depth": MAX_DISCOVERY_DEPTH,
            "truncated": True,
        }

    from .provider_store import providers_file

    settings = await user_settings(request, principal)
    user_file = providers_file(user=principal.user)
    local_specs = load_provider_specs(data_dir=user_file.parent, env=os.environ)
    local_entries = await asyncio.gather(*(
        discover_provider_models(
            spec.with_settings(settings.get(spec.id)),
            runtime="local",
            cache=_catalog_cache,
            depth=incoming_depth,
            max_depth=MAX_DISCOVERY_DEPTH,
        )
        for spec in local_specs
    ))

    remote_entries = []
    default: dict[str, object] = {}
    truncated = incoming_depth >= MAX_DISCOVERY_DEPTH
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is not None and getattr(runtime, "mode", "local") == "remote" and incoming_depth < MAX_DISCOVERY_DEPTH:
        remote_payload = await runtime.remote_catalog(depth=incoming_depth, settings=settings)
        truncated = truncated or bool(remote_payload.get("truncated"))
        # Older servers do not report a default. Leave it out rather than claim that there is none.
        if "default" in remote_payload:
            default["default"] = remote_payload["default"]
        from agent_workbench_core import ModelEntry, ProviderCatalogEntry

        for item in remote_payload.get("providers") or []:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            models = [
                ModelEntry(
                    id=str(m["id"]),
                    label=str(m.get("label") or m["id"]),
                    sources=[s for s in (m.get("sources") or []) if s in {"static", "discovered"}],
                    runtimes=["remote"],
                )
                for m in (item.get("models") or [])
                if isinstance(m, dict) and isinstance(m.get("id"), str)
            ]
            remote_entries.append(
                ProviderCatalogEntry(
                    id=item["id"],
                    type=str(item.get("type") or "openai"),
                    name=str(item.get("name") or item["id"]),
                    base_url=str(item.get("base_url") or ""),
                    config_hash=str(item.get("config_hash") or ""),
                    enabled=bool(item.get("enabled", True)),
                    has_key=bool(item.get("has_key", False)),
                    models=models,
                    runtimes=["remote"],
                    truncated=bool(item.get("truncated", False)),
                    discovery=item["discovery"] if item.get("discovery") in {"ok", "failed"} else "off",
                )
            )

    merged = merge_provider_catalogs(
        list(local_entries),
        remote_entries,
        max_depth=MAX_DISCOVERY_DEPTH,
        current_depth=incoming_depth,
    )
    return {
        # Merging may add a suffix such as "@remote" to an ID.
        "providers": [{**entry.as_dict(), "customized": entry.id.split("@")[0] in settings} for entry in merged],
        **default,
        "depth": incoming_depth,
        "max_depth": MAX_DISCOVERY_DEPTH,
        "truncated": truncated,
    }


def _build_spec_for_saved(saved) -> ProviderSpec:
    return ProviderSpec(
        id=saved.id,
        type=saved.type,
        name=saved.name,
        base_url=saved.base_url,
        api_key=saved.api_key,
        enabled=saved.enabled,
        static_models=saved.models,
        discovery_enabled=saved.discovery_enabled,
    )


def selected_model(
    request: Request, remote: bool, owner: str = "default"
) -> BaseChatModel | None:
    provider = agent_header(request, "provider") or None
    key = agent_header(request, "key").strip()
    name = agent_header(request, "model")
    if not provider and not key:
        return None
    if provider == "none" and not key:
        return None
    if remote:
        # Remote Aegra mode resolves models from its full server-side provider list
        # using config['configurable'] = {provider, model, effort}. Never forward raw
        # API keys into checkpoint configs.
        return None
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
    resolved_provider = provider
    base_url = BASE.get(provider or "", "")
    custom_base = False
    if provider and provider.startswith("prov_"):
        saved = get_provider(provider, user=_user_from_owner(owner))
        if saved is None:
            raise HTTPException(403, "Reconnect the selected account in Settings.")
        resolved_provider = saved.type
        key = saved.api_key
        base_url = saved.base_url
        custom_base = base_url.rstrip("/") != DEFAULT_BASE_URLS[saved.type]
    if resolved_provider not in BASE:
        raise HTTPException(422, "Unknown provider")
    check_key(resolved_provider, key, custom_base=custom_base)
    name = name or (OPENAI_MODEL if resolved_provider == "openai" else "")
    # A saved provider also runs the IDs that its user added, whatever they are called.
    saved_model = bool(provider and provider.startswith("prov_") and valid_model_id(name))
    if not saved_model and not selectable(resolved_provider, name, custom_base=custom_base):
        raise HTTPException(422, "Select a chat model.")
    effort = agent_header(request, "effort").strip()
    if effort and effort not in effort_levels(resolved_provider, name):
        raise HTTPException(422, "This model does not support that reasoning effort.")
    if resolved_provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        options: dict[str, object] = {"reasoning_effort": effort} if effort else {}
        if custom_base:
            options["anthropic_api_url"] = base_url
        return ChatAnthropic(
            model=name, api_key=key, max_retries=1, timeout=90, max_tokens=8192, **options
        )
    from langchain_openai import ChatOpenAI

    options = (
        {"reasoning_effort": effort}
        if effort
        else {"reasoning_effort": "minimal"}
        if resolved_provider == "openai" and not custom_base and name == OPENAI_MODEL
        else {}
    )
    if resolved_provider == "openai" and not custom_base:
        # LangChain asks for token usage only without a base URL, and one is always set here.
        options["stream_usage"] = True
    return ChatOpenAI(
        model=name,
        api_key=key,
        base_url=base_url,
        **options,
        max_retries=1,
        timeout=90,
        use_responses_api=resolved_provider == "openai" and not custom_base and "codex" in name,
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
