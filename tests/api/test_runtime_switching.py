"""Tests for live runtime mode switching, persistence, Aegra version probing, and cloud guard."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from agent_workbench_core import DiscoveryCache, ModelEntry, provider_registry
from agent_workbench_core.fake_llm import RENDER_REPLIES
from apps.api.aegra import custom_routes as aegra_custom_routes
from apps.api.aegra.graphs import chat as build_aegra_chat, resolve_server_model
from apps.api.fastapi import aegra_runtime, main as api_main
from apps.api.fastapi.aegra_runtime import AegraRuntime
from apps.api.fastapi.runtime_manager import RuntimeConfig, runtime_config_path, validate_remote_url


@pytest.fixture()
def isolated_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AGENT_STATE_PATH", str(tmp_path / "runs.db"))
    monkeypatch.delenv("AGENT_DEPLOYMENT_PROFILE", raising=False)
    monkeypatch.delenv("AGENT_ALLOW_LOCAL_RUNTIME", raising=False)
    monkeypatch.delenv("AGENT_ALLOW_REMOTE_SWITCH", raising=False)
    monkeypatch.delenv("AGENT_ALLOW_PRIVATE_REMOTE_URLS", raising=False)

    orig_config = RuntimeConfig(
        mode=api_main.runtime_manager.config.mode,
        remote_url=api_main.runtime_manager.config.remote_url,
        remote_api_key=api_main.runtime_manager.config.remote_api_key,
        remote_version=api_main.runtime_manager.config.remote_version,
    )
    api_main.runtime_manager.config = RuntimeConfig(
        mode="local",
        remote_url="http://127.0.0.1:2026",
        remote_api_key="",
        remote_version=None,
    )
    api_main.runtime_manager._apply_runtime()
    api_main.app.state.runtime = api_main._active_runtime()
    try:
        yield tmp_path
    finally:
        api_main.runtime_manager.config = orig_config
        api_main.runtime_manager._apply_runtime()
        api_main.app.state.runtime = api_main._active_runtime()


def test_aegra_custom_routes_exposes_runtime_info():
    async def verify():
        transport = httpx.ASGITransport(app=aegra_custom_routes.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://aegra.test") as client:
            resp = await client.get("/runtime/info")
            assert resp.status_code == 200
            data = resp.json()
            assert data["server"] == "aegra"
            assert isinstance(data["version"], str) and data["version"]
            assert "chat" in data["graphs"]

    asyncio.run(verify())


@pytest.fixture
def litellm_server(monkeypatch):
    """Aegra configured for one LiteLLM Proxy that answers with a single model."""
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "NVIDIA_API_KEY", "OPENROUTER_API_KEY",
                 "LLM_BASE_URL", "LLM_MODEL", "AGENT_MODEL", "LLM_DISCOVERY", "AGENT_ENABLE_FAKE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "litellm")
    monkeypatch.setenv("LITELLM_BASE_URL", "http://litellm.test/v1")
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    monkeypatch.setenv("LITELLM_MODELS", "team/embed-manual")
    monkeypatch.setattr(aegra_custom_routes, "_cache", DiscoveryCache())

    async def models(spec, **_kwargs):
        assert spec.models_url == "http://litellm.test/v1/models"
        return [ModelEntry(id="google/gemma-4-31b-it", label="Gemma", sources=["discovered"])]

    monkeypatch.setattr(provider_registry, "_fetch_models", models)


def test_aegra_catalog_reports_discovered_models_and_the_default(litellm_server, monkeypatch):
    async def catalog():
        transport = httpx.ASGITransport(app=aegra_custom_routes.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://aegra.test") as client:
            return (await client.get("/providers/catalog")).raise_for_status().json()

    data = asyncio.run(catalog())
    [provider] = data["providers"]
    assert [m["id"] for m in provider["models"]] == ["google/gemma-4-31b-it", "team/embed-manual"]
    assert provider["discovery"] == "ok"
    assert data["default"] is None
    monkeypatch.setenv("LLM_MODEL", "google/gemma-4-31b-it")
    assert asyncio.run(catalog())["default"] == {"provider": "litellm", "model": "google/gemma-4-31b-it"}


def test_aegra_catalog_takes_user_settings_the_way_aegra_loads_the_file(litellm_server):
    spec = importlib.util.spec_from_file_location("custom_app_module", aegra_custom_routes.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # Aegra does not add it to sys.modules.

    async def catalog():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=module.app), base_url="http://aegra.test"
        ) as client:
            body = {"settings": {"litellm": {"discovery_enabled": False, "models": ["mine/chat"]}}}
            return (await client.post("/providers/catalog", json=body)).raise_for_status().json()

    [provider] = asyncio.run(catalog())["providers"]
    assert (provider["discovery"], [m["id"] for m in provider["models"]]) == ("off", ["mine/chat"])


def test_aegra_runs_the_chosen_server_model(litellm_server, monkeypatch):
    chosen = resolve_server_model({"provider": "litellm", "model": "google/gemma-4-31b-it"})
    assert (chosen.model_name, str(chosen.openai_api_base)) == ("google/gemma-4-31b-it", "http://litellm.test/v1")
    assert chosen.request_timeout == 180
    # An ID added by hand is accepted even when its name does not look like a chat model.
    assert resolve_server_model({"provider": "litellm", "model": "team/embed-manual"}).model_name == "team/embed-manual"
    # Users add their own IDs too, so only a malformed one is refused here.
    assert resolve_server_model({"provider": "litellm", "model": "mine/audio-chat"}).model_name == "mine/audio-chat"
    with pytest.raises(ValueError, match="not a valid model ID"):
        resolve_server_model({"provider": "litellm", "model": "not a model"})
    # Aegra builds the graph without a model to read a thread's state. Only a run may fail.
    graph = build_aegra_chat({"configurable": {"thread_id": "one"}})
    with pytest.raises(ValueError, match="Choose a model"):
        asyncio.run(graph.ainvoke({"messages": [("human", "hi")]}))
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-20b")
    for config in ({}, {"provider": "server"}, {"provider": "litellm"}):
        assert resolve_server_model(config).model_name == "openai/gpt-oss-20b"


def test_aegra_runs_the_offline_model_without_listing_it(litellm_server, monkeypatch):
    """The Gallery's Tests tab must also work on a server that has a real provider."""
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("AGENT_FAKE_LATENCY", "0")
    model = resolve_server_model({"provider": "fake"})
    assert model.invoke("Rendering test: table").text == RENDER_REPLIES["table"]

    async def catalog():
        transport = httpx.ASGITransport(app=aegra_custom_routes.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://aegra.test") as client:
            return (await client.get("/providers/catalog")).raise_for_status().json()

    assert [entry["id"] for entry in asyncio.run(catalog())["providers"]] == ["litellm"]


def test_each_user_changes_discovery_over_the_server_defaults(litellm_server, monkeypatch, tmp_path):
    """The environment gives initial values. What a user changes is stored in the database under that user."""
    for name in ("LLM_PROVIDER", "LITELLM_API_KEY"):
        monkeypatch.delenv(name)
    aegra_env = {"LLM_PROVIDER": "litellm", "LITELLM_BASE_URL": "http://litellm.test/v1",
                 "LITELLM_API_KEY": "sk-test", "LITELLM_MODELS": "team/embed-manual", "LLM_DISCOVERY": "false"}
    monkeypatch.setattr(aegra_custom_routes, "os", SimpleNamespace(environ=aegra_env, getenv=aegra_env.get))
    monkeypatch.setattr(aegra_custom_routes, "_data_dir", lambda: None)
    monkeypatch.setenv("AGENT_USER_TOKENS", json.dumps({"ada": "token-ada-0123456789", "bob": "token-bob-0123456789"}))
    monkeypatch.setenv("AGENT_STATE_PATH", str(tmp_path / "runs.db"))
    # The API talks to the real Aegra routes, over HTTP.
    real = httpx.AsyncClient
    monkeypatch.setattr(aegra_runtime, "httpx", SimpleNamespace(
        HTTPError=httpx.HTTPError,
        AsyncClient=lambda **_: real(transport=httpx.ASGITransport(app=aegra_custom_routes.app)),
    ))
    path = tmp_path / "runs.db"

    async def verify():
        transport = httpx.ASGITransport(app=api_main.app)
        async with real(transport=transport, base_url="http://test") as client:
            async def call(user, method="GET", url="/providers/catalog", **kwargs):
                headers = {"Authorization": f"Bearer token-{user}-0123456789"}
                return await client.request(method, url, headers=headers, **kwargs)

            async def listed(user):
                data = (await call(user)).raise_for_status().json()
                [item] = [p for p in data["providers"] if p["runtimes"] == ["remote"]]
                return item["discovery"], item["customized"], [m["id"] for m in item["models"]]

            settings = "/providers/settings/litellm"
            initial = ("off", False, ["team/embed-manual"])
            assert await listed("ada") == initial
            # One field at a time: turning discovery on keeps the server's added models.
            saved = await call("ada", "PATCH", settings, json={"discovery_enabled": True})
            assert saved.json() == {"discovery_enabled": True, "models": None, "customized": True}
            assert await listed("ada") == ("ok", True, ["google/gemma-4-31b-it", "team/embed-manual"])
            await call("ada", "PATCH", settings, json={"models": [" mine/chat ", "mine/chat", ""]})
            assert await listed("ada") == ("ok", True, ["google/gemma-4-31b-it", "mine/chat"])
            assert await listed("bob") == initial

            # The settings outlive the process.
            api_main.configure_direct_store(path)
            api_main.app.state.runtime = remote
            assert await listed("ada") == ("ok", True, ["google/gemma-4-31b-it", "mine/chat"])

            # null goes back to the initial values.
            reset = await call("ada", "PATCH", settings, json={"discovery_enabled": None, "models": None})
            assert reset.json() == {"discovery_enabled": None, "models": None, "customized": False}
            assert await listed("ada") == initial

            assert (await call("ada", "PATCH", settings, json={"models": ["not a model"]})).status_code == 422
            assert (await call("ada", "PATCH", "/providers/settings/unknown", json={})).status_code == 404
            assert (await client.patch(settings, json={"discovery_enabled": True})).status_code == 401

    previous = api_main.store
    remote = AegraRuntime("http://aegra.test")
    try:
        monkeypatch.setattr(api_main, "store", None)
        api_main.configure_direct_store(path)
        api_main.app.state.runtime = remote
        asyncio.run(verify())
    finally:
        if api_main.store is not None:
            api_main.store.close()
        api_main.store = previous
        api_main.app.state.store = previous
        api_main.app.state.runtime = api_main._active_runtime()


@pytest.mark.parametrize(("model", "status"), [("google/gemma-4-31b-it", 202), ("openai/gpt-oss-20b", 409)])
def test_remote_approval_needs_the_model_that_started_the_run(monkeypatch, model, status):
    """The remote server builds the model, so the API compares the names that the client sends."""
    run_id = uuid4()
    snapshot = api_main.Snapshot(
        id=run_id, thread_id=run_id, kind="pipeline", prompt="one", status="waiting", approval="one",
        provider="litellm", model_label="google/gemma-4-31b-it",
    )
    run = api_main.Run(snapshot)
    started = []
    monkeypatch.setattr(api_main, "store", None)
    monkeypatch.setitem(api_main.runs, run_id, run)
    monkeypatch.setattr(api_main, "_active_aegra", lambda: object())
    monkeypatch.setattr(api_main, "start_run", lambda *args, **_kwargs: started.append(args))

    async def approve():
        run.task = asyncio.create_task(asyncio.sleep(0))
        await run.task
        transport = httpx.ASGITransport(app=api_main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(f"/runs/{run_id}/resume", json={"approved": True},
                                     headers={"X-Agent-Provider": "litellm", "X-Agent-Model": model})

    response = asyncio.run(approve())
    assert response.status_code == status, response.text
    assert len(started) == (status == 202)


def test_live_runtime_switch_persists_and_probes_version(
    isolated_runtime: Path, monkeypatch: pytest.MonkeyPatch
):
    async def fake_server_info(self: AegraRuntime) -> dict[str, object]:
        return {
            "mode": "remote",
            "connected": True,
            "url": self.url,
            "server": "aegra",
            "version": "0.13.3",
            "graphs": ["chat", "pipeline", "planned_workflow"],
            "latency_ms": 12.4,
        }

    async def fake_remote_catalog(self: AegraRuntime, *, depth: int = 0, settings=None) -> dict[str, object]:
        return {
            "providers": [{"id": "fake", "type": "fake", "name": "FakeLLM", "models": []}],
            "depth": depth + 1,
            "max_depth": 1,
            "truncated": True,
        }

    monkeypatch.setattr(AegraRuntime, "server_info", fake_server_info)
    monkeypatch.setattr(AegraRuntime, "remote_catalog", fake_remote_catalog)

    async def verify():
        transport = httpx.ASGITransport(app=api_main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as client:
            # 1. Initial local mode
            r0 = await client.get("/runtime")
            assert r0.status_code == 200
            assert r0.json()["mode"] == "local"
            assert r0.json()["capabilities"]["allow_local_runtime"] is True

            # 2. Test candidate remote connection without switching
            rt = await client.post(
                "/runtime/test",
                json={"remote_url": "http://127.0.0.1:2026", "remote_api_key": "secret-key"},
            )
            assert rt.status_code == 200
            test_data = rt.json()
            assert test_data["connected"] is True
            assert test_data["version"] == "0.13.3"
            assert test_data["provider_count"] == 1
            assert api_main.runtime_manager.mode == "local"

            # 3. Hot-swap to remote mode
            ru = await client.put(
                "/runtime",
                json={
                    "mode": "remote",
                    "remote_url": "http://127.0.0.1:2026",
                    "remote_api_key": "secret-key",
                },
            )
            assert ru.status_code == 200
            updated = ru.json()
            assert updated["mode"] == "remote"
            assert updated["remote_connected"] is True
            assert updated["remote_version"] == "0.13.3"
            assert updated["has_remote_api_key"] is True
            assert "secret-key" not in json.dumps(updated)
            assert api_main.app.state.runtime.mode == "remote"

            # Persisted to runtime.json inside app data folder
            saved_path = runtime_config_path()
            assert saved_path.is_file()
            saved = json.loads(saved_path.read_text(encoding="utf-8"))
            assert saved["mode"] == "remote"
            assert saved["remote_version"] == "0.13.3"

            # /providers/default reflects hot-swapped remote mode
            pd = await client.get("/providers/default")
            assert pd.status_code == 200
            assert pd.json()["execution_mode"] == "remote"
            assert pd.json()["remote_version"] == "0.13.3"

            # 4. Hot-swap back to local mode
            rl = await client.put("/runtime", json={"mode": "local"})
            assert rl.status_code == 200
            assert rl.json()["mode"] == "local"
            assert api_main.app.state.runtime.mode == "local"

    asyncio.run(verify())


def test_cloud_profile_blocks_local_switch_and_ssrf(
    isolated_runtime: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("AGENT_DEPLOYMENT_PROFILE", "cloud")

    async def verify():
        transport = httpx.ASGITransport(app=api_main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as client:
            r = await client.put("/runtime", json={"mode": "local"})
            assert r.status_code == 403

            # Cloud SSRF guard blocks metadata and loopback URLs
            r_meta = await client.post(
                "/runtime/test", json={"remote_url": "http://169.254.169.254/latest"}
            )
            assert r_meta.status_code == 403

            r_loop = await client.post(
                "/runtime/test", json={"remote_url": "http://127.0.0.1:2026"}
            )
            assert r_loop.status_code == 403

    asyncio.run(verify())

    # Public HTTPS URL passes cloud validation
    assert validate_remote_url("https://aegra.example.com/", profile="cloud") == "https://aegra.example.com"
