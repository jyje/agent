"""Unit tests for the shared multi-provider registry, hash-based union, and depth-1 guard."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from agent_workbench_core import (
    MAX_DISCOVERY_DEPTH,
    DiscoveryCache,
    ModelEntry,
    ProviderCatalogEntry,
    ProviderConfigurationError,
    ProviderSettings,
    ProviderSpec,
    build_chat_model,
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

            # A second call for the same connection hits the cache, even with another user's settings.
            second = await discover_provider_models(spec, cache=cache, client=client, depth=0)
            assert {m.id for m in second.models} == {"gpt-5-mini", "gpt-4o", "gpt-4.1"}
            other = spec.with_settings(ProviderSettings(models=["gpt-mine"]))
            assert [m.id for m in (await discover_provider_models(other, cache=cache, client=client)).models] == [
                "gpt-5-mini", "gpt-4.1", "gpt-mine"]
            assert len(calls) == 1

            # Rotating the key changes the connection and evicts the stale entry.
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
            assert cache.get(spec.id, spec.connection_hash) is None
            assert cache.get(rotated.id, rotated.connection_hash) is not None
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


LITELLM_ENV = {
    "LLM_PROVIDER": "litellm",
    "LITELLM_BASE_URL": "http://litellm.test:4000/v1",
    "LITELLM_API_KEY": "sk-test",
}


def _catalog(env, handler):
    """Resolve the one provider that env configures and return it with the requests it made."""
    seen: list[httpx.Request] = []

    def record(request):
        seen.append(request)
        return handler(request)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(record)) as client:
            [spec] = load_provider_specs(env=env)
            return await discover_provider_models(spec, client=client)

    return asyncio.run(run()), seen


def _listing(*ids):
    return lambda _request: httpx.Response(200, json={"object": "list", "data": [{"id": i} for i in ids]})


def test_discovered_models_lead_and_manual_ones_are_added():
    entry, [request] = _catalog(
        LITELLM_ENV | {"LITELLM_MODELS": "team/manual, google/gemma-4-31b-it, nvidia/embed-by-hand"},
        _listing("google/gemma-4-31b-it", "openai/gpt-oss-20b", "nvidia/llama-nemotron-embed-1b-v2",
                 "qwen/qwen-image", "black-forest-labs/flux.2-klein-4b", "openrouter/*"),
    )
    assert str(request.url) == "http://litellm.test:4000/v1/models"
    assert request.headers["authorization"] == "Bearer sk-test"
    # Embedding, image and wildcard entries are not chat models. An ID added by hand is trusted.
    assert [(m.id, m.sources) for m in entry.models] == [
        ("google/gemma-4-31b-it", ["discovered", "static"]),
        ("openai/gpt-oss-20b", ["discovered"]),
        ("team/manual", ["static"]),
        ("nvidia/embed-by-hand", ["static"]),
    ]
    assert entry.discovery == "ok"


@pytest.mark.parametrize("env", [{"LITELLM_DISCOVERY": "false"}, {"LLM_DISCOVERY": "0"}])
def test_discovery_can_be_turned_off(env):
    entry, requests = _catalog(LITELLM_ENV | env | {"LITELLM_MODELS": "team/manual"}, _listing("other"))
    assert requests == []
    assert [m.id for m in entry.models] == ["team/manual"]
    assert entry.discovery == "off"


def test_provider_setting_wins_over_the_shared_one():
    env = LITELLM_ENV | {"OPENAI_API_KEY": "sk-openai", "LLM_DISCOVERY": "false", "LITELLM_DISCOVERY": "true"}
    assert {s.id: s.discovery_enabled for s in load_provider_specs(env=env)} == {"openai": False, "litellm": True}
    with pytest.raises(ProviderConfigurationError, match="LITELLM_DISCOVERY must be true or false"):
        load_provider_specs(env=LITELLM_ENV | {"LITELLM_DISCOVERY": "maybe"})


@pytest.mark.parametrize("response", [httpx.Response(401), httpx.Response(200, json=[]), httpx.Response(200, text="<html>")])
def test_failed_discovery_keeps_manual_models_and_is_reported(response, caplog):
    entry, _ = _catalog(LITELLM_ENV | {"LITELLM_MODELS": "team/manual"}, lambda _request: response)
    assert [m.id for m in entry.models] == ["team/manual"]
    assert entry.discovery == "failed"
    assert "litellm" in caplog.text and "sk-test" not in caplog.text


@pytest.mark.parametrize("base", ["http://gateway.test", "http://gateway.test/", "http://gateway.test/v1"])
@pytest.mark.parametrize(("credential", "header", "value"), [
    ("LLM_API_KEY", "x-api-key", "test"), ("LLM_AUTH_TOKEN", "authorization", "Bearer test"),
])
def test_anthropic_compatible_discovery_follows_its_api(base, credential, header, value):
    env = {"LLM_PROVIDER": "anthropic-compatible", "LLM_BASE_URL": base, credential: "test"}
    entry, [request] = _catalog(env, _listing("claude-test"))
    assert request.url.path == "/v1/models"
    assert request.headers["anthropic-version"]
    assert request.headers[header] == value
    assert ("x-api-key" in request.headers) != ("authorization" in request.headers)
    assert [m.id for m in entry.models] == ["claude-test"]

    [spec] = load_provider_specs(env=env)
    model = build_chat_model(spec, "claude-test")
    sent = model.anthropic_auth_token if credential == "LLM_AUTH_TOKEN" else model.anthropic_api_key
    assert sent.get_secret_value() == "test"
