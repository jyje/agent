"""Shared multi-provider registry with static + discovery union by config hash and depth-1 guard."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

import httpx
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel, Field, field_validator

from .fake_llm import FakeLLM
from .providers import ProviderConfigurationError, _trace_clients

logger = logging.getLogger(__name__)

ProviderKind = Literal[
    "fake",
    "openai",
    "anthropic",
    "gemini",
    "nim",
    "openrouter",
    "litellm",
    "openai-compatible",
    "anthropic-compatible",
]

ModelSource = Literal["static", "discovered"]
RuntimeOrigin = Literal["local", "remote"]
# "off" means that only the models added by hand are listed.
DiscoveryStatus = Literal["ok", "failed", "off"]

DISCOVERY_DEPTH_HEADER = "X-Agent-Discovery-Depth"
MAX_DISCOVERY_DEPTH = 1
ANTHROPIC_VERSION = "2023-06-01"

DEFAULT_PROVIDER_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "nim": "https://integrate.api.nvidia.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}

DEFAULT_STATIC_MODELS: dict[str, list[str]] = {
    "fake": ["pattern"],
    "openai": ["gpt-4.1-mini"],
    "nim": ["nvidia/nemotron-3.5-lightning-30b-a3b"],
}

_EXCLUDED_MODEL_RE = re.compile(
    r"embed|rerank|whisper|tts|audio|image|imagen|\bflux|veo-|aqa|realtime|transcribe|moderation|dall-e|deep-research",
    re.I,
)
_MODEL_ID_RE = re.compile(r"^[a-zA-Z0-9._:/+-]{1,200}$")
_SAFE_ID_RE = re.compile(r"^prov_[a-zA-Z0-9_-]{8,64}$")


def normalize_model_id(provider_type: str, raw_id: str) -> str:
    if provider_type == "gemini" and raw_id.startswith("models/"):
        return raw_id[len("models/") :]
    return raw_id


def selectable_model(provider_type: str, name: str, *, custom_base: bool = False) -> bool:
    if not _MODEL_ID_RE.fullmatch(name):
        return False
    if provider_type == "fake":
        return True
    if not custom_base and provider_type == "openai" and not name.startswith(("gpt-", "o1", "o3", "o4", "ft:")):
        return False
    if not custom_base and provider_type == "anthropic" and not name.startswith("claude-"):
        return False
    if not custom_base and provider_type == "gemini" and not name.startswith(("gemini-", "gemma-")):
        return False
    return not _EXCLUDED_MODEL_RE.search(name)


def valid_model_id(name: str) -> bool:
    """Accept any well-formed ID. Models that an operator adds by hand skip the chat-model filter."""
    return bool(_MODEL_ID_RE.fullmatch(name))


class ProviderSettings(BaseModel):
    """One user's discovery settings for a provider. None follows the server's initial value."""

    discovery_enabled: bool | None = None
    models: list[str] | None = Field(default=None, max_length=200)

    @field_validator("models")
    @classmethod
    def _clean_models(cls, models: list[str] | None) -> list[str] | None:
        if models is None:
            return None
        cleaned = _dedupe_preserve([m.strip() for m in models if m.strip()])
        if invalid := next((m for m in cleaned if not valid_model_id(m)), None):
            raise ValueError(f"Invalid model ID: {invalid[:80]}")
        return cleaned


def key_fingerprint(api_key: str | None) -> str:
    """One-way truncated SHA-256 fingerprint for config hashing without exposing secrets."""
    cleaned = (api_key or "").strip()
    if not cleaned:
        return "none"
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def compute_config_hash(
    *,
    provider_type: str,
    base_url: str,
    api_key: str | None = None,
    static_models: list[str] | tuple[str, ...] = (),
    discovery_enabled: bool = True,
    extra: Mapping[str, object] | None = None,
) -> str:
    canonical = {
        "type": provider_type.strip().lower(),
        "base_url": base_url.strip().rstrip("/"),
        "key_fp": key_fingerprint(api_key),
        "static_models": sorted({m.strip() for m in static_models if m and m.strip()}),
        "discovery_enabled": bool(discovery_enabled),
        "extra": dict(sorted((extra or {}).items())),
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


@dataclass
class ProviderSpec:
    id: str
    type: ProviderKind
    name: str
    base_url: str = ""
    api_key: str = field(default="", repr=False)
    enabled: bool = True
    static_models: list[str] = field(default_factory=list)
    discovery_enabled: bool = True
    extra: dict[str, object] = field(default_factory=dict)

    @property
    def custom_base(self) -> bool:
        default = DEFAULT_PROVIDER_BASE_URLS.get(self.type, "")
        return bool(self.base_url and default and self.base_url.rstrip("/") != default)

    @property
    def models_url(self) -> str:
        """Where the provider's API lists its models."""
        base = self.base_url.rstrip("/")
        # Anthropic clients take a base URL without /v1 and add it themselves.
        if self.type == "anthropic-compatible" and not base.endswith("/v1"):
            base += "/v1"
        return base + "/models"

    @property
    def bearer(self) -> bool:
        """Anthropic-compatible gateways accept a bearer token in place of x-api-key."""
        return self.extra.get("auth") == "bearer"

    def with_settings(self, settings: ProviderSettings | None) -> ProviderSpec:
        """Put one user's settings over the initial values from the environment."""
        if settings is None:
            return self
        return replace(
            self,
            static_models=self.static_models if settings.models is None else list(settings.models),
            discovery_enabled=(
                self.discovery_enabled if settings.discovery_enabled is None else settings.discovery_enabled
            ),
        )

    @property
    def connection_hash(self) -> str:
        """Identifies the connection alone, so users with different settings share one cached list."""
        return compute_config_hash(
            provider_type=self.type, base_url=self.base_url, api_key=self.api_key, extra=self.extra
        )

    @property
    def config_hash(self) -> str:
        return compute_config_hash(
            provider_type=self.type,
            base_url=self.base_url,
            api_key=self.api_key,
            static_models=self.static_models,
            discovery_enabled=self.discovery_enabled,
            extra=self.extra,
        )

    def public(self) -> dict[str, object]:
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "base_url": self.base_url,
            "enabled": self.enabled,
            "has_key": bool(self.api_key),
            "models": list(self.static_models),
            "discovery_enabled": self.discovery_enabled,
            "config_hash": self.config_hash,
        }


@dataclass
class ModelEntry:
    id: str
    label: str
    sources: list[ModelSource] = field(default_factory=list)
    runtimes: list[RuntimeOrigin] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "label": self.label,
            "sources": list(self.sources),
            "runtimes": list(self.runtimes),
        }


@dataclass
class ProviderCatalogEntry:
    id: str
    type: str
    name: str
    base_url: str
    config_hash: str
    enabled: bool = True
    has_key: bool = False
    models: list[ModelEntry] = field(default_factory=list)
    runtimes: list[RuntimeOrigin] = field(default_factory=list)
    truncated: bool = False
    discovery: DiscoveryStatus = "off"

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "base_url": self.base_url,
            "config_hash": self.config_hash,
            "enabled": self.enabled,
            "has_key": self.has_key,
            "models": [m.as_dict() for m in self.models],
            "runtimes": list(self.runtimes),
            "truncated": self.truncated,
            "discovery": self.discovery,
        }


def _dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def merge_model_entries(
    first: list[ModelEntry], second: list[ModelEntry]
) -> list[ModelEntry]:
    """Union model lists by canonical ID, preserving provenance flags."""
    merged: dict[str, ModelEntry] = {}
    for entry in (*first, *second):
        existing = merged.get(entry.id)
        if existing is None:
            merged[entry.id] = ModelEntry(
                id=entry.id,
                label=entry.label or entry.id,
                sources=list(_dedupe_preserve(list(entry.sources))),  # type: ignore[arg-type]
                runtimes=list(_dedupe_preserve(list(entry.runtimes))),  # type: ignore[arg-type]
            )
        else:
            if existing.label == existing.id and entry.label and entry.label != entry.id:
                existing.label = entry.label
            existing.sources = _dedupe_preserve([*existing.sources, *entry.sources])  # type: ignore[assignment]
            existing.runtimes = _dedupe_preserve([*existing.runtimes, *entry.runtimes])  # type: ignore[assignment]
    return list(merged.values())


def merge_provider_catalogs(
    local_entries: list[ProviderCatalogEntry],
    remote_entries: list[ProviderCatalogEntry],
    *,
    max_depth: int = MAX_DISCOVERY_DEPTH,
    current_depth: int = 0,
) -> list[ProviderCatalogEntry]:
    """Merge local and remote catalogs.

    Entries with the same (id, config_hash) take the union of their models.
    Entries with the same id but a different config_hash remain separate
    (keyed by '<id>@<hash[:6]>') so divergent configs never silently overwrite.
    """
    if current_depth >= max_depth:
        return [
            ProviderCatalogEntry(
                **{**entry.__dict__, "models": list(entry.models), "runtimes": list(entry.runtimes), "truncated": entry.truncated or bool(remote_entries)}
            )
            for entry in local_entries
        ]

    by_key: dict[tuple[str, str], ProviderCatalogEntry] = {}
    ids_seen: dict[str, set[str]] = {}
    for entry in (*local_entries, *remote_entries):
        key = (entry.id, entry.config_hash)
        ids_seen.setdefault(entry.id, set()).add(entry.config_hash)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = ProviderCatalogEntry(
                id=entry.id,
                type=entry.type,
                name=entry.name,
                base_url=entry.base_url,
                config_hash=entry.config_hash,
                enabled=entry.enabled,
                has_key=entry.has_key,
                models=merge_model_entries([], entry.models),
                runtimes=list(_dedupe_preserve(list(entry.runtimes))),  # type: ignore[arg-type]
                truncated=entry.truncated,
                discovery=entry.discovery,
            )
        else:
            if "ok" in (existing.discovery, entry.discovery):
                existing.discovery = "ok"
            existing.models = merge_model_entries(existing.models, entry.models)
            existing.runtimes = _dedupe_preserve([*existing.runtimes, *entry.runtimes])  # type: ignore[assignment]
            existing.has_key = existing.has_key or entry.has_key
            existing.enabled = existing.enabled or entry.enabled
            existing.truncated = existing.truncated or entry.truncated

    result: list[ProviderCatalogEntry] = []
    for (pid, cfg_hash), entry in by_key.items():
        if len(ids_seen[pid]) > 1:
            suffix = "remote" if entry.runtimes == ["remote"] else "local" if entry.runtimes == ["local"] else cfg_hash[:6]
            entry.id = f"{pid}@{suffix}" if (len({e.runtimes[0] if len(e.runtimes) == 1 else "" for (k, _), e in by_key.items() if k == pid}) == len(ids_seen[pid])) else f"{pid}@{cfg_hash[:6]}"
        result.append(entry)
    return result


class DiscoveryCache:
    """In-memory TTL cache keyed by (provider_id, hash of its connection)."""

    def __init__(self, ttl_seconds: float = 300.0):
        self.ttl_seconds = ttl_seconds
        self._entries: dict[tuple[str, str], tuple[float, list[ModelEntry]]] = {}

    def get(self, provider_id: str, config_hash: str) -> list[ModelEntry] | None:
        item = self._entries.get((provider_id, config_hash))
        if item is None:
            return None
        expires_at, models = item
        if time.monotonic() >= expires_at:
            self._entries.pop((provider_id, config_hash), None)
            return None
        return list(models)

    def put(self, provider_id: str, config_hash: str, models: list[ModelEntry]) -> None:
        # Evict any stale hashes for the same provider ID so divergent configs cannot leak.
        for key in [k for k in self._entries if k[0] == provider_id and k[1] != config_hash]:
            self._entries.pop(key, None)
        self._entries[(provider_id, config_hash)] = (time.monotonic() + self.ttl_seconds, list(models))


def _load_json_providers(path: Path) -> list[ProviderSpec]:
    if not path.is_file() or path.is_symlink():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    specs: list[ProviderSpec] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        ptype = str(entry.get("type") or "").strip().lower()
        pid = entry.get("id")
        name = entry.get("name")
        api_key = entry.get("api_key")
        if (
            ptype not in DEFAULT_PROVIDER_BASE_URLS
            or not isinstance(pid, str)
            or not _SAFE_ID_RE.fullmatch(pid)
            or not isinstance(name, str)
            or not isinstance(api_key, str)
        ):
            continue
        base_url = str(entry.get("base_url") or "").strip().rstrip("/") or DEFAULT_PROVIDER_BASE_URLS[ptype]
        raw_models = entry.get("models")
        static_models = (
            [m.strip() for m in raw_models if isinstance(m, str) and m.strip()]
            if isinstance(raw_models, list)
            else []
        )
        discovery_enabled = bool(entry.get("discovery_enabled", True))
        specs.append(
            ProviderSpec(
                id=pid,
                type=ptype,  # type: ignore[arg-type]
                name=name.strip(),
                base_url=base_url,
                api_key=api_key,
                enabled=bool(entry.get("enabled", True)),
                static_models=static_models,
                discovery_enabled=discovery_enabled,
            )
        )
    return specs


def discovery_enabled(prefix: str, env: Mapping[str, str]) -> bool:
    """Read <PREFIX>_DISCOVERY, then LLM_DISCOVERY for every provider. Discovery is on by default."""
    for name in dict.fromkeys((f"{prefix}_DISCOVERY", "LLM_DISCOVERY")):
        raw = env.get(name, "").strip().lower()
        if not raw:
            continue
        if raw in {"1", "true"}:
            return True
        if raw in {"0", "false"}:
            return False
        raise ProviderConfigurationError(f"{name} must be true or false.")
    return True


def load_provider_specs(
    *,
    data_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> list[ProviderSpec]:
    """Load ALL configured providers simultaneously (never pick-one locked)."""
    environ = env if env is not None else os.environ
    specs: list[ProviderSpec] = []
    seen_ids: set[str] = set()

    if data_dir is not None:
        for spec in _load_json_providers(data_dir / "providers.json"):
            if spec.enabled:
                specs.append(spec)
                seen_ids.add(spec.id)

    def _split_models(env_key: str, default: list[str] | None = None) -> list[str]:
        raw = environ.get(env_key, "").strip()
        if raw:
            return [m.strip() for m in raw.split(",") if m.strip()]
        return list(default or [])

    llm_provider = environ.get("LLM_PROVIDER", "").strip().lower()
    # (id and type, name, variable prefix)
    env_defs: list[tuple[ProviderKind, str, str]] = [
        ("openai", "OpenAI API", "OPENAI"),
        ("anthropic", "Anthropic API", "ANTHROPIC"),
        ("gemini", "Google AI API", "GEMINI"),
        ("nim", "NVIDIA NIM API", "NVIDIA"),
        ("openrouter", "OpenRouter", "OPENROUTER"),
        ("litellm", "LiteLLM Proxy", "LITELLM"),
        ("openai-compatible", "OpenAI Compatible", "LLM"),
        ("anthropic-compatible", "Anthropic Compatible", "LLM"),
    ]
    for ptype, name, prefix in env_defs:
        if ptype in seen_ids:
            continue
        base_url = environ.get(f"{prefix}_BASE_URL", "").strip() or DEFAULT_PROVIDER_BASE_URLS.get(ptype, "")
        api_key = environ.get(f"{prefix}_API_KEY", "").strip()
        extra: dict[str, object] = {}
        if ptype == "anthropic-compatible" and (token := environ.get("LLM_AUTH_TOKEN", "").strip()):
            api_key, extra = token, {"auth": "bearer"}
        if not (api_key and base_url):
            continue
        # Both generic providers read the LLM_ variables, so LLM_PROVIDER picks the protocol.
        if ptype == "openai-compatible" and llm_provider == "anthropic-compatible":
            continue
        if ptype == "anthropic-compatible" and llm_provider != "anthropic-compatible":
            continue
        specs.append(
            ProviderSpec(
                id=ptype,
                type=ptype,
                name=name,
                base_url=base_url.rstrip("/"),
                api_key=api_key,
                static_models=_split_models(f"{prefix}_MODELS", DEFAULT_STATIC_MODELS.get(ptype)),
                discovery_enabled=discovery_enabled(prefix, environ),
                extra=extra,
            )
        )
        seen_ids.add(ptype)

    # Include FakeLLM when requested or when no live provider keys are configured.
    if environ.get("LLM_PROVIDER", "").strip().lower() == "fake" or environ.get("AGENT_ENABLE_FAKE", "").strip() == "1" or not specs:
        if "fake" not in seen_ids:
            specs.append(
                ProviderSpec(
                    id="fake",
                    type="fake",
                    name="FakeLLM",
                    static_models=list(DEFAULT_STATIC_MODELS["fake"]),
                    discovery_enabled=False,
                )
            )
    return specs


async def discover_provider_models(
    spec: ProviderSpec,
    *,
    runtime: RuntimeOrigin = "local",
    cache: DiscoveryCache | None = None,
    client: httpx.AsyncClient | None = None,
    depth: int = 0,
    max_depth: int = MAX_DISCOVERY_DEPTH,
    visited: set[str] | None = None,
) -> ProviderCatalogEntry:
    """List the provider's own models first, then the ones added by hand."""
    static_entries = [
        ModelEntry(id=m, label=m, sources=["static"], runtimes=[runtime])
        for m in _dedupe_preserve(list(spec.static_models))
        if valid_model_id(m)
    ]
    truncated = False
    status: DiscoveryStatus = "off"
    discovered_entries: list[ModelEntry] = []

    if spec.discovery_enabled and spec.type != "fake" and spec.base_url and spec.api_key:
        if depth >= max_depth or spec.base_url.rstrip("/") in (visited or ()):
            truncated = True
        else:
            cached = cache.get(spec.id, spec.connection_hash) if cache is not None else None
            if cached is None:
                cached = await _fetch_models(spec, runtime=runtime, depth=depth + 1, client=client)
                if cache is not None and cached:
                    cache.put(spec.id, spec.connection_hash, cached)
            status = "failed" if cached is None else "ok"
            discovered_entries = [
                ModelEntry(id=e.id, label=e.label, sources=list(e.sources), runtimes=[runtime])
                for e in cached or []
            ]

    return ProviderCatalogEntry(
        id=spec.id,
        type=spec.type,
        name=spec.name,
        base_url=spec.base_url,
        config_hash=spec.config_hash,
        enabled=spec.enabled,
        has_key=bool(spec.api_key),
        models=merge_model_entries(discovered_entries, static_entries),
        runtimes=[runtime],
        truncated=truncated,
        discovery=status,
    )


async def _fetch_models(
    spec: ProviderSpec,
    *,
    runtime: RuntimeOrigin,
    depth: int,
    client: httpx.AsyncClient | None = None,
) -> list[ModelEntry] | None:
    """Ask the provider for its models. None means that the request failed."""
    anthropic = spec.type in {"anthropic", "anthropic-compatible"}
    headers = (
        {"x-api-key": spec.api_key}
        if anthropic and not spec.bearer
        else {"Authorization": f"Bearer {spec.api_key}"}
    )
    if anthropic:
        headers["anthropic-version"] = ANTHROPIC_VERSION
    if depth > 0 and spec.custom_base:
        headers[DISCOVERY_DEPTH_HEADER] = str(depth)
    params = {"limit": 1000} if anthropic else None
    own_client = client is None
    # Shorter than the API's wait for this server's catalog, so one slow provider cannot hide the others.
    http = client or httpx.AsyncClient(timeout=10)
    try:
        response = await http.get(spec.models_url, headers=headers, params=params)
        response.raise_for_status()
        payload = response.json()
        entries = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            raise ValueError("Unexpected models payload")
        result: list[ModelEntry] = []
        for item in entries:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            model_id = normalize_model_id(spec.type, item["id"])
            if not selectable_model(spec.type, model_id, custom_base=spec.custom_base):
                continue
            display = item.get("display_name")
            label = display if isinstance(display, str) and display else model_id
            result.append(ModelEntry(id=model_id, label=label, sources=["discovered"], runtimes=[runtime]))
        return result
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        # Neither the key nor the response body belongs in the log.
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        logger.warning("Model discovery failed for provider %s (%s)", spec.id, status)
        return None
    finally:
        if own_client:
            await http.aclose()


def build_chat_model(
    spec: ProviderSpec,
    model: str | None = None,
    *,
    api_key: str | None = None,
    effort: str | None = None,
    timeout: float = 90.0,
) -> BaseChatModel:
    """Build a LangChain chat model from a ProviderSpec (shared across FastAPI and Aegra)."""
    if spec.type == "fake":
        latency = float(os.getenv("AGENT_FAKE_LATENCY") or os.getenv("ORBIT_FAKE_LATENCY", "0.6"))
        return FakeLLM(latency=latency)

    resolved_key = (api_key if api_key is not None else spec.api_key).strip()
    if not resolved_key:
        raise ProviderConfigurationError(f"Missing API key for provider '{spec.name}'.")

    chosen = (model or (spec.static_models[0] if spec.static_models else "")).strip()
    if not chosen:
        raise ProviderConfigurationError(f"Select a model for provider '{spec.name}'.")

    if not math.isfinite(timeout) or timeout <= 0:
        raise ProviderConfigurationError("Timeout must be a positive number of seconds.")

    if spec.type == "nim":
        from langchain_nvidia_ai_endpoints import ChatNVIDIA

        options: dict[str, object] = {"model": chosen, "timeout": timeout, "api_key": resolved_key}
        if spec.base_url:
            options["base_url"] = spec.base_url
        if thinking := os.getenv("LLM_ENABLE_THINKING"):
            if thinking.lower() in {"true", "false"}:
                options["model_kwargs"] = {"chat_template_kwargs": {"enable_thinking": thinking.lower() == "true"}}
        return ChatNVIDIA(**options)

    if spec.type == "openrouter":
        from langchain_openrouter import ChatOpenRouter

        return ChatOpenRouter(model=chosen, api_key=resolved_key, timeout=math.ceil(timeout))

    if spec.type in {"anthropic", "anthropic-compatible"}:
        import httpx2
        from langchain_anthropic import ChatAnthropic

        options = {"reasoning_effort": effort} if effort else {}
        base = spec.base_url.rstrip("/")
        if spec.type == "anthropic-compatible":
            if base.endswith("/v1"):
                base = base[:-3]
            return ChatAnthropic(
                model=chosen,
                base_url=base,
                api_key=None if spec.bearer else resolved_key,
                auth_token=resolved_key if spec.bearer else None,
                timeout=timeout,
                max_retries=1,
                max_tokens=8192,
                **options,
                **_trace_clients(httpx2, timeout),
            )
        if spec.custom_base:
            options["anthropic_api_url"] = base
        return ChatAnthropic(
            model=chosen,
            api_key=resolved_key,
            max_retries=1,
            timeout=timeout,
            max_tokens=8192,
            **options,
        )

    from langchain_openai import ChatOpenAI

    if spec.type == "openai-compatible":
        import httpx as _httpx

        endpoint = os.getenv("LLM_OPENAI_API", "chat-completions")
        return ChatOpenAI(
            model=chosen,
            api_key=resolved_key,
            base_url=spec.base_url,
            timeout=timeout,
            use_responses_api=endpoint == "responses",
            **_trace_clients(_httpx, timeout),
        )

    extra_opts: dict[str, object] = {"reasoning_effort": effort} if effort else {}
    if spec.type == "litellm" or (spec.type == "openai" and not spec.custom_base):
        # LangChain asks for token usage only without a base URL, and one is always set here.
        extra_opts["stream_usage"] = True
    return ChatOpenAI(
        model=chosen,
        api_key=resolved_key,
        base_url=spec.base_url or DEFAULT_PROVIDER_BASE_URLS.get(spec.type) or None,
        max_retries=1,
        timeout=timeout,
        use_responses_api=spec.type == "openai" and not spec.custom_base and "codex" in chosen,
        **extra_opts,
    )
