"""Custom Agent Server HTTP routes mounted alongside Aegra's Agent Protocol endpoints."""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import os
from pathlib import Path
from typing import Annotated

from agent_workbench_core import (
    DISCOVERY_DEPTH_HEADER,
    MAX_DISCOVERY_DEPTH,
    DiscoveryCache,
    ProviderSettings,
    default_model,
    discover_provider_models,
    load_provider_specs,
)
from fastapi import Body, FastAPI, Request

from apps.api.aegra.redis_cluster import install_redis_cluster_adapter

install_redis_cluster_adapter()

app = FastAPI(title="jyje/agent Aegra extensions")
_cache = DiscoveryCache(ttl_seconds=300.0)


def _aegra_version() -> str:
    try:
        return importlib.metadata.version("aegra-api")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _configured_graphs() -> list[str]:
    config_path = Path(__file__).with_name("aegra.json")
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    graphs = payload.get("graphs")
    return sorted(graphs.keys()) if isinstance(graphs, dict) else []


@app.get("/runtime/info")
async def runtime_info() -> dict[str, object]:
    """Expose server identity, version, and registered graphs for live UI discovery."""
    return {
        "server": "aegra",
        "version": _aegra_version(),
        "graphs": _configured_graphs(),
        "max_discovery_depth": MAX_DISCOVERY_DEPTH,
    }


def _data_dir() -> Path | None:
    configured = os.getenv("AGENT_STATE_PATH", "").strip()
    if configured:
        return Path(configured).expanduser().parent
    default_dir = Path.home() / ".jyje" / "agent"
    if default_dir.is_dir():
        return default_dir
    return Path("/var/lib/jyje-agent") if Path("/var/lib/jyje-agent").is_dir() else None


def _default_model() -> dict[str, str] | None:
    """The model for runs that choose none, or None when the server has no default."""
    provider, model = default_model()
    return {"provider": provider, "model": model} if model else None


@app.get("/providers/catalog")
async def provider_catalog(request: Request) -> dict[str, object]:
    return await build_catalog(request, {})


@app.post("/providers/catalog")
async def provider_catalog_for_user(
    request: Request, settings: Annotated[dict[str, ProviderSettings], Body(embed=True)]
) -> dict[str, object]:
    """The same with the calling user's settings by provider ID, which the API keeps in its database."""
    # Aegra loads this file without registering it as a module, so it cannot declare models of its own.
    return await build_catalog(request, settings)


async def build_catalog(
    request: Request, settings: dict[str, ProviderSettings]
) -> dict[str, object]:
    """Return this server's providers: the models each API lists, then the ones added by hand.

    Enforces MAX_DISCOVERY_DEPTH = 1 for provider-to-provider recursion:
    depth 0 (local caller) -> depth 1 (this remote server) resolves this server's
    direct providers and refuses any deeper nested remote hops. Never returns API keys.
    """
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

    specs = load_provider_specs(data_dir=_data_dir(), env=os.environ)
    # Do not recurse into nested remote aggregators once we are at MAX_DISCOVERY_DEPTH.
    truncated = incoming_depth >= MAX_DISCOVERY_DEPTH
    entries = await asyncio.gather(
        *(
            discover_provider_models(
                spec.with_settings(settings.get(spec.id)),
                runtime="remote",
                cache=_cache,
                # Resolve this server's own direct provider /models endpoints once (depth=0).
                depth=0,
                max_depth=MAX_DISCOVERY_DEPTH,
            )
            for spec in specs
        )
    )
    for entry in entries:
        entry.truncated = entry.truncated or truncated
    return {
        "providers": [entry.as_dict() for entry in entries],
        "default": _default_model(),
        "depth": incoming_depth,
        "max_depth": MAX_DISCOVERY_DEPTH,
        "truncated": truncated,
    }
