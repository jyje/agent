"""Tests for the allowlisted ~/.jyje/agent/bin/ local launcher and cloud router gating."""

from __future__ import annotations

import asyncio
import stat
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from apps.api.fastapi import main as api_main
from apps.api.fastapi.local_launcher import LocalLauncher, build_local_runtime_router
from apps.api.fastapi.runtime_manager import runtime_capabilities


def _make_script(path: Path) -> None:
    path.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def test_local_launcher_start_status_stop_and_allowlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(mode=0o700)
    monkeypatch.setenv("AGENT_LOCAL_BIN_DIR", str(bin_dir))
    monkeypatch.delenv("AGENT_DEPLOYMENT_PROFILE", raising=False)
    monkeypatch.delenv("AGENT_ALLOW_LOCAL_RUNTIME", raising=False)

    script = bin_dir / "local-agent.sh"
    _make_script(script)
    # Non-allowlisted script must never appear in available launchers
    _make_script(bin_dir / "arbitrary.sh")

    async def verify():
        transport = httpx.ASGITransport(app=api_main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as client:
            st0 = await client.get("/runtime/local/status")
            assert st0.status_code == 200
            data0 = st0.json()
            assert data0["available"] == ["local-agent.sh"]
            assert data0["running"] is False

            # Reject arbitrary / path-traversal names
            bad = await client.post("/runtime/local/start", json={"launcher": "../local-agent.sh"})
            assert bad.status_code == 422
            bad2 = await client.post("/runtime/local/start", json={"launcher": "arbitrary.sh"})
            assert bad2.status_code == 422

            # Start allowlisted launcher
            started = await client.post("/runtime/local/start", json={"launcher": "local-agent.sh"})
            assert started.status_code == 200
            sd = started.json()
            assert sd["running"] is True
            assert sd["launcher"] == "local-agent.sh"
            assert isinstance(sd["pid"], int)

            # Stop launcher cleanly
            stopped = await client.post("/runtime/local/stop")
            assert stopped.status_code == 200
            assert stopped.json()["running"] is False

    asyncio.run(verify())


def test_cloud_profile_blocks_local_launcher_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("AGENT_LOCAL_BIN_DIR", str(tmp_path / "bin"))
    monkeypatch.setenv("AGENT_DEPLOYMENT_PROFILE", "cloud")

    assert runtime_capabilities()["allow_local_runtime"] is False

    async def verify():
        # Dynamic check returns 403 on an already-mounted router
        transport = httpx.ASGITransport(app=api_main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as client:
            r = await client.get("/runtime/local/status")
            assert r.status_code == 403

        # Fresh cloud app omits the local router altogether (404)
        cloud_app = FastAPI()
        if runtime_capabilities()["allow_local_runtime"]:
            cloud_app.include_router(
                build_local_runtime_router(LocalLauncher(), require_access=lambda _req: asyncio.sleep(0))
            )
        cloud_transport = httpx.ASGITransport(app=cloud_app)
        async with httpx.AsyncClient(transport=cloud_transport, base_url="http://cloud.test") as client:
            r404 = await client.get("/runtime/local/status")
            assert r404.status_code == 404

    asyncio.run(verify())
