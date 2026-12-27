"""Persistent saved API model providers stored in the local app folder."""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import HTTPException

from agent_workbench_core import ProviderSettings, compute_config_hash

from .device_store import write_private

ProviderType = Literal["openai", "anthropic", "gemini"]

DEFAULT_BASE_URLS: dict[ProviderType, str] = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}

RESERVED_NAMES = {
    "openai codex",
    "codex",
    "nvidia nim",
    "nvidia nim api",
    "github copilot",
    "fakellm",
    "no llm",
    "server default",
}

_SAFE_USER = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SAFE_ID = re.compile(r"^prov_[a-zA-Z0-9_-]{8,64}$")


@dataclass
class SavedProvider:
    id: str
    type: ProviderType
    name: str
    base_url: str
    api_key: str
    enabled: bool = True
    models: list[str] = field(default_factory=list)
    discovery_enabled: bool = True

    @property
    def config_hash(self) -> str:
        return compute_config_hash(
            provider_type=self.type,
            base_url=self.base_url,
            api_key=self.api_key,
            static_models=self.models,
            discovery_enabled=self.discovery_enabled,
        )

    def with_settings(self, settings: ProviderSettings | None) -> SavedProvider:
        """The file holds the connection and initial values. The user's own settings are in the database."""
        if settings is None:
            return self
        return replace(
            self,
            models=self.models if settings.models is None else list(settings.models),
            discovery_enabled=(
                self.discovery_enabled if settings.discovery_enabled is None else settings.discovery_enabled
            ),
        )

    def public(self) -> dict[str, object]:
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "base_url": self.base_url,
            "enabled": self.enabled,
            "has_key": bool(self.api_key),
            "models": list(self.models),
            "discovery_enabled": self.discovery_enabled,
            "config_hash": self.config_hash,
        }


def _app_data_root() -> Path:
    configured = os.getenv("AGENT_STATE_PATH", "").strip()
    if configured:
        root = Path(configured).expanduser().parent
        root.mkdir(parents=True, exist_ok=True)
        return root
    from .device_store import agent_data_dir

    return agent_data_dir()


def providers_file(user: str | None = None) -> Path:
    root = _app_data_root()
    if user and user != "desktop":
        if not _SAFE_USER.fullmatch(user):
            raise HTTPException(403, "Invalid user scope for saved providers.")
        target = root / "users" / user
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        return target / "providers.json"
    return root / "providers.json"


def normalize_name(name: str) -> str:
    cleaned = " ".join(name.strip().split())
    if not cleaned or len(cleaned) > 64:
        raise HTTPException(422, "Provider name must be between 1 and 64 characters.")
    return cleaned


def normalize_base_url(provider_type: ProviderType, base_url: str | None) -> str:
    raw = (base_url or "").strip().rstrip("/")
    if not raw:
        return DEFAULT_BASE_URLS[provider_type]
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(422, "Base URL must be a valid http or https URL.")
    return raw


def _validate_unique_name(
    items: list[SavedProvider], name: str, exclude_id: str | None = None
) -> None:
    key = name.casefold()
    if key in RESERVED_NAMES:
        raise HTTPException(409, f"Provider name '{name}' is reserved.")
    for item in items:
        if item.id != exclude_id and item.name.casefold() == key:
            raise HTTPException(409, f"Provider name '{name}' already exists.")


def load_providers(user: str | None = None) -> list[SavedProvider]:
    path = providers_file(user)
    if not path.is_file() or path.is_symlink():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    items: list[SavedProvider] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        ptype = entry.get("type")
        pid = entry.get("id")
        name = entry.get("name")
        api_key = entry.get("api_key")
        if (
            ptype not in DEFAULT_BASE_URLS
            or not isinstance(pid, str)
            or not _SAFE_ID.fullmatch(pid)
            or not isinstance(name, str)
            or not isinstance(api_key, str)
        ):
            continue
        base_url = entry.get("base_url")
        if not isinstance(base_url, str) or not base_url.strip():
            base_url = DEFAULT_BASE_URLS[ptype]
        raw_models = entry.get("models")
        models = (
            [m.strip() for m in raw_models if isinstance(m, str) and m.strip()]
            if isinstance(raw_models, list)
            else []
        )
        items.append(
            SavedProvider(
                id=pid,
                type=ptype,
                name=name.strip(),
                base_url=base_url.strip().rstrip("/"),
                api_key=api_key,
                enabled=bool(entry.get("enabled", True)),
                models=models,
                discovery_enabled=bool(entry.get("discovery_enabled", True)),
            )
        )
    return items


def save_providers(items: list[SavedProvider], user: str | None = None) -> None:
    path = providers_file(user)
    payload = json.dumps([asdict(item) for item in items], indent=2).encode("utf-8")
    write_private(path, payload)


def get_provider(provider_id: str, user: str | None = None) -> SavedProvider | None:
    if not _SAFE_ID.fullmatch(provider_id):
        return None
    for item in load_providers(user):
        if item.id == provider_id:
            return item
    return None


def create_provider(
    *,
    provider_type: ProviderType,
    name: str,
    api_key: str,
    base_url: str | None = None,
    enabled: bool = True,
    models: list[str] | None = None,
    discovery_enabled: bool = True,
    user: str | None = None,
) -> SavedProvider:
    if provider_type not in DEFAULT_BASE_URLS:
        raise HTTPException(422, "Unsupported provider type.")
    cleaned_name = normalize_name(name)
    cleaned_key = api_key.strip()
    if not cleaned_key or not cleaned_key.isascii() or not cleaned_key.isprintable():
        raise HTTPException(422, "Check your API key in Settings.")
    cleaned_url = normalize_base_url(provider_type, base_url)
    cleaned_models = [m.strip() for m in (models or []) if m and m.strip()]
    items = load_providers(user)
    _validate_unique_name(items, cleaned_name)
    entry = SavedProvider(
        id=f"prov_{secrets.token_urlsafe(12)}",
        type=provider_type,
        name=cleaned_name,
        base_url=cleaned_url,
        api_key=cleaned_key,
        enabled=enabled,
        models=cleaned_models,
        discovery_enabled=discovery_enabled,
    )
    items.append(entry)
    save_providers(items, user)
    return entry


def update_provider(
    provider_id: str,
    *,
    name: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    enabled: bool | None = None,
    user: str | None = None,
) -> SavedProvider:
    items = load_providers(user)
    target = next((item for item in items if item.id == provider_id), None)
    if target is None:
        raise HTTPException(404, "Provider not found.")
    if name is not None:
        cleaned_name = normalize_name(name)
        _validate_unique_name(items, cleaned_name, exclude_id=provider_id)
        target.name = cleaned_name
    if base_url is not None:
        target.base_url = normalize_base_url(target.type, base_url)
    if api_key is not None and api_key.strip():
        cleaned_key = api_key.strip()
        if not cleaned_key.isascii() or not cleaned_key.isprintable():
            raise HTTPException(422, "Check your API key in Settings.")
        target.api_key = cleaned_key
    if enabled is not None:
        target.enabled = enabled
    save_providers(items, user)
    return target


def delete_provider(provider_id: str, user: str | None = None) -> bool:
    items = load_providers(user)
    remaining = [item for item in items if item.id != provider_id]
    if len(remaining) == len(items):
        raise HTTPException(404, "Provider not found.")
    save_providers(remaining, user)
    return True
