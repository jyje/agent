"""Tests for live runtime mode switching, persistence, Aegra version probing, and cloud guard."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from apps.api.aegra import custom_routes as aegra_custom_routes
from apps.api.fastapi import main as api_main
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

    async def fake_remote_catalog(self: AegraRuntime, *, depth: int = 0) -> dict[str, object]:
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
