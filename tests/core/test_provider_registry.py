"""Unit tests for the shared multi-provider registry, hash-based union, and depth-1 guard."""

from __future__ import annotations

import asyncio
import json

import httpx

from agent_workbench_core import (
    MAX_DISCOVERY_DEPTH,
    DiscoveryCache,
    ModelEntry,
    ProviderCatalogEntry,
    ProviderSpec,
    compute_config_hash,
    discover_provider_models,
    load_provider_specs,
    merge_provider_catalogs,
)


def test_load_provider_specs_returns_all_configured_providers(tmp_path):
    (tmp_path / "providers.json").write_text(
        json.dumps(
            [
                {
                    "id": "prov_workopenai",
                    "type": "openai",
                    "name": "Work OpenAI",
                    "base_url": "https://api.openai.com/v1",
                    "api_key": "sk-work-123",
                    "enabled": True,
                    "models": ["gpt-5-mini", "gpt-4.1"],
                    "discovery_enabled": True,
                },
                {
                    "id": "prov_disabled01",
                    "type": "anthropic",
                    "name": "Disabled Claude",
                    "api_key": "sk-ant-off",
                    "enabled": False,
                },
            ]
        ),
        encoding="utf-8",
    )
    specs = load_provider_specs(
        data_dir=tmp_path,
        env={
            "OPENAI_API_KEY": "sk-env-openai",
            "ANTHROPIC_API_KEY": "sk-ant-env",
            "GEMINI_API_KEY": "AIza-env",
            "NVIDIA_API_KEY": "nvapi-env",
        },
    )
    ids = {spec.id for spec in specs}
    assert {"prov_workopenai", "openai", "anthropic", "gemini", "nim"} <= ids
    assert "prov_disabled01" not in ids
    # Secret API keys never appear in public() or config_hash.
    work = next(spec for spec in specs if spec.id == "prov_workopenai")
    public = work.public()
    assert "api_key" not in public
    assert "sk-work-123" not in json.dumps(public)
    assert work.models if hasattr(work, "models") else work.static_models == ["gpt-5-mini", "gpt-4.1"]


def test_config_hash_union_and_divergence_separation():
    shared_hash = compute_config_hash(
        provider_type="openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-same",
        static_models=["gpt-5-mini"],
        discovery_enabled=True,
    )
    different_hash = compute_config_hash(
        provider_type="openai",
        base_url="https://proxy.example.com/v1",
        api_key="sk-same",
        static_models=["gpt-5-mini"],
        discovery_enabled=True,
    )
    assert shared_hash != different_hash

    local_same = ProviderCatalogEntry(
        id="openai",
        type="openai",
        name="OpenAI API",
        base_url="https://api.openai.com/v1",
        config_hash=shared_hash,
        has_key=True,
        models=[ModelEntry(id="gpt-5-mini", label="gpt-5-mini", sources=["static"], runtimes=["local"])],
        runtimes=["local"],
    )
    remote_same = ProviderCatalogEntry(
        id="openai",
        type="openai",
        name="OpenAI API",
        base_url="https://api.openai.com/v1",
        config_hash=shared_hash,
        has_key=True,
        models=[
            ModelEntry(id="gpt-5-mini", label="GPT-5 Mini", sources=["discovered"], runtimes=["remote"]),
            ModelEntry(id="gpt-4.1", label="gpt-4.1", sources=["discovered"], runtimes=["remote"]),
        ],
        runtimes=["remote"],
    )
    merged = merge_provider_catalogs([local_same], [remote_same])
    assert len(merged) == 1
    assert merged[0].id == "openai"
    assert merged[0].runtimes == ["local", "remote"]
    models = {m.id: m for m in merged[0].models}
    assert set(models) == {"gpt-5-mini", "gpt-4.1"}
    assert models["gpt-5-mini"].sources == ["static", "discovered"]
    assert models["gpt-5-mini"].runtimes == ["local", "remote"]
    assert models["gpt-5-mini"].label == "GPT-5 Mini"

    # Divergent config_hash must NOT overwrite or merge under the same entry.
    remote_diff = ProviderCatalogEntry(
        id="openai",
        type="openai",
        name="OpenAI API",
        base_url="https://proxy.example.com/v1",
        config_hash=different_hash,
        has_key=True,
        models=[ModelEntry(id="gpt-proxy", label="gpt-proxy", sources=["discovered"], runtimes=["remote"])],
        runtimes=["remote"],
    )
    separated = merge_provider_catalogs([local_same], [remote_diff])
    assert len(separated) == 2
    assert {e.id for e in separated} == {"openai@local", "openai@remote"}


def test_discovery_union_cache_eviction_and_depth_one_cap():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(
            200,
            json={"data": [{"id": "gpt-5-mini", "display_name": "GPT-5 Mini"}, {"id": "gpt-4.1"}]},
        )

    spec = ProviderSpec(
        id="openai",
        type="openai",
        name="OpenAI API",
        base_url="https://api.openai.com/v1",
        api_key="sk-test-1",
        static_models=["gpt-5-mini", "gpt-4o"],
        discovery_enabled=True,
    )
    cache = DiscoveryCache(ttl_seconds=60.0)

    async def verify():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            first = await discover_provider_models(spec, cache=cache, client=client, depth=0)
            assert first.truncated is False
            assert {m.id for m in first.models} == {"gpt-5-mini", "gpt-4o", "gpt-4.1"}
            assert len(calls) == 1

            # Second call with same config_hash hits cache.
            second = await discover_provider_models(spec, cache=cache, client=client, depth=0)
            assert {m.id for m in second.models} == {"gpt-5-mini", "gpt-4o", "gpt-4.1"}
            assert len(calls) == 1

            # Rotating key changes config_hash and evicts stale cache entry.
            rotated = ProviderSpec(
                id="openai",
                type="openai",
                name="OpenAI API",
                base_url="https://api.openai.com/v1",
                api_key="sk-test-2",
                static_models=["gpt-5-mini"],
                discovery_enabled=True,
            )
            assert rotated.config_hash != spec.config_hash
            third = await discover_provider_models(rotated, cache=cache, client=client, depth=0)
            assert len(calls) == 2
            assert cache.get(spec.id, spec.config_hash) is None
            assert cache.get(rotated.id, rotated.config_hash) is not None
            assert {m.id for m in third.models} == {"gpt-5-mini", "gpt-4.1"}

            # Recursion depth cap: depth >= MAX_DISCOVERY_DEPTH skips remote discovery.
            capped = await discover_provider_models(
                rotated, cache=cache, client=client, depth=MAX_DISCOVERY_DEPTH
            )
            assert capped.truncated is True
            assert len(calls) == 2
            assert [m.id for m in capped.models] == ["gpt-5-mini"]

            # Cycle guard: already-visited URL stops immediately.
            cycled = await discover_provider_models(
                rotated,
                cache=cache,
                client=client,
                depth=0,
                visited={"https://api.openai.com/v1"},
            )
            assert cycled.truncated is True
            assert len(calls) == 2

    asyncio.run(verify())


def test_merge_provider_catalogs_stops_at_max_depth():
    local = [
        ProviderCatalogEntry(
            id="fake",
            type="fake",
            name="FakeLLM",
            base_url="",
            config_hash="abc",
            models=[ModelEntry(id="pattern", label="pattern", sources=["static"], runtimes=["local"])],
            runtimes=["local"],
        )
    ]
    remote = [
        ProviderCatalogEntry(
            id="openai",
            type="openai",
            name="OpenAI",
            base_url="https://api.openai.com/v1",
            config_hash="def",
            models=[ModelEntry(id="gpt-5-mini", label="gpt-5-mini", sources=["discovered"], runtimes=["remote"])],
            runtimes=["remote"],
        )
    ]
    result = merge_provider_catalogs(local, remote, max_depth=1, current_depth=1)
    assert len(result) == 1
    assert result[0].id == "fake"
    assert result[0].truncated is True
