"""The guest view runs without an account, and nothing a guest does reaches a store."""

import asyncio
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from apps.api.fastapi import guest, main

ROOT = Path(__file__).resolve().parents[2]
ISOLATED = {
    "AGENT_GUEST_SERVER": "1", "AGENT_STATE_PATH": "none",
    "AGENT_EXECUTION_MODE": "local", "LLM_PROVIDER": "fake",
}
TOKENS = "alice=token-alice-123"


@pytest.fixture(scope="module")
def guest_server(tmp_path_factory):
    """A real guest server with its own process, home folder and working directory."""
    folder = tmp_path_factory.mktemp("guest")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {"PATH": os.environ["PATH"], "HOME": str(folder), "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONPATH": f"{ROOT}{os.pathsep}{ROOT / 'core/src'}", **ISOLATED}
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "apps.api.fastapi.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=folder, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            assert process.poll() is None, "The guest server stopped at startup."
            try:
                if httpx.get(url + "/health", trust_env=False).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            pytest.fail("The guest server did not start.")
        yield url, folder
    finally:
        process.terminate()
        process.wait(timeout=20)


@pytest.fixture
def api(guest_server, monkeypatch):
    """The normal API with sign-in, its store, and the gateway in front of it."""
    monkeypatch.setenv("AGENT_USER_TOKENS", TOKENS)
    monkeypatch.setenv("AGENT_GUEST_URL", guest_server[0])

    def client():
        return AsyncClient(
            transport=ASGITransport(app=guest.GuestGateway(main.app, guest_server[0])), base_url="http://test"
        )

    return client


def dump(path: Path) -> list[str]:
    with sqlite3.connect(path) as db:
        return list(db.iterdump())


async def finish(api, kind="chat", **body):
    created = await api.post(
        "/runs", json={"kind": kind, "prompt": "hello guest", **body}, headers={"x-agent-provider": "fake"}
    )
    run = created.raise_for_status().json()
    events = await api.get(f"/runs/{run['id']}/events")
    return [json.loads(line[6:]) for line in events.text.splitlines() if line.startswith("data: ")]


def test_a_guest_can_run_everything_and_the_store_stays_the_same(api, guest_server, isolated_direct_store, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A guest reached the store.")

    async def verify():
        async with main.app.router.lifespan_context(main.app), api() as web, api() as other:
            before = dump(isolated_direct_store)
            for name in [item for item in dir(main.store) if not item.startswith("_")]:
                if callable(getattr(main.store, name)) and name not in {"close", "get_user_session"}:
                    monkeypatch.setattr(main.store, name, refuse, raising=False)

            assert (await web.get("/runs/" + str(uuid4()))).status_code == 401
            page = (await web.get("/providers/default")).json()
            assert not page["authenticated"] and not page["guest"]
            assert [method["id"] for method in page["sign_in_methods"]] == ["token", "guest"]

            entered = await web.post("/auth/guest")
            assert entered.json() == {"authenticated": True, "user": None, "guest": True}
            assert "HttpOnly" in entered.headers["set-cookie"]
            page = (await web.get("/providers/default")).json()
            assert page["guest"] and page["authenticated"] and not page["persistent"]

            first = (await finish(web))[-1]
            assert first["status"] == "completed" and first["output"]
            second = (await finish(web, thread_id=first["thread_id"]))[-1]
            assert second["status"] == "completed" and second["thread_id"] == first["thread_id"]
            waiting = (await finish_until_waiting(web))
            assert (await web.post(f"/runs/{waiting}/resume", json={"approved": True},
                                   headers={"x-agent-provider": "fake"})).status_code == 202
            assert (await web.post(f"/runs/{first['id']}/feedback", json={"value": 1})).json()["sync"] == "local"
            assert len((await web.get("/observability")).json()["traces"]) == 3

            # Another guest sees none of it.
            await other.post("/auth/guest")
            assert (await other.get(f"/runs/{first['id']}")).status_code == 404
            assert (await other.get("/observability")).json()["traces"] == []

            assert (await web.delete(f"/sessions/{first['thread_id']}")).status_code == 200
            assert (await web.get(f"/runs/{first['id']}")).status_code == 404

            await web.post("/auth/logout")
            assert (await web.get("/observability")).status_code == 401
            monkeypatch.undo()
            assert not main.runs
            assert dump(isolated_direct_store) == before
        # The guest server wrote no file either.
        assert [path for path in guest_server[1].rglob("*") if path.is_file()] == []

    asyncio.run(verify())


async def finish_until_waiting(api) -> str:
    run = (await api.post("/runs", json={"kind": "pipeline", "prompt": "draft"},
                          headers={"x-agent-provider": "fake"})).raise_for_status().json()
    for _ in range(100):
        if (await api.get(f"/runs/{run['id']}")).json()["status"] == "waiting":
            return run["id"]
        await asyncio.sleep(0.1)
    raise AssertionError("The pipeline did not ask for approval.")


@pytest.mark.parametrize(("method", "path"), [
    ("PUT", "/runtime"), ("GET", "/runtime"), ("POST", "/runtime/test"), ("GET", "/providers/saved"),
    ("POST", "/providers/saved"), ("PATCH", "/providers/settings/openai"), ("GET", "/providers/catalog"),
    ("POST", "/providers/openai/models"), ("POST", "/providers/codex/device"), ("GET", "/openapi.json"),
    ("PATCH", f"/sessions/{UUID(int=1)}"), ("POST", f"/sessions/{UUID(int=1)}/fork"), ("GET", "/runs/../runtime"),
])
def test_a_guest_cannot_reach_settings(api, method, path):
    async def verify():
        async with api() as web:
            await web.post("/auth/guest")
            assert (await web.request(method, path, json={})).status_code == 403

    asyncio.run(verify())


def test_a_guest_uses_only_the_offline_model(api):
    async def verify():
        async with api() as web:
            await web.post("/auth/guest")
            body = {"kind": "chat", "prompt": "hello"}
            for provider in ("openai", "server", "codex", "prov_1"):
                headers = {"x-agent-provider": provider, "x-agent-key": "sk-example"}
                assert (await web.post("/runs", json=body, headers=headers)).status_code == 403
            large = await web.post("/runs", json={**body, "prompt": "x" * guest.MAX_BODY})
            assert large.status_code == 413

    asyncio.run(verify())


def test_an_account_always_wins_over_the_guest_view(api):
    async def verify():
        async with main.app.router.lifespan_context(main.app), api() as web:
            await web.post("/auth/session", json={"token": "token-alice-123"})
            assert (await web.post("/auth/guest")).json() == {"authenticated": True, "user": "alice", "guest": False}
            web.cookies.set(guest.GUEST_COOKIE, "g" * 40, domain="test.local")
            page = (await web.get("/providers/default")).json()
            assert page["user"] == "alice" and not page["guest"]
        async with api() as web:
            headers = {"authorization": "Bearer token-alice-123", "cookie": f"{guest.GUEST_COOKIE}={'g' * 40}"}
            assert (await web.get("/providers/default", headers=headers)).json()["user"] == "alice"

    asyncio.run(verify())


def test_the_guest_view_is_off_unless_it_is_configured(monkeypatch):
    async def verify():
        async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as web:
            assert (await web.post("/auth/guest")).status_code == 404
            return (await web.get("/providers/default")).json()["sign_in_methods"]

    monkeypatch.setenv("AGENT_USER_TOKENS", TOKENS)
    monkeypatch.delenv("AGENT_GUEST_URL", raising=False)
    assert [method["id"] for method in asyncio.run(verify())] == ["token"]
    # An open server needs no guest view.
    monkeypatch.delenv("AGENT_USER_TOKENS")
    monkeypatch.setenv("AGENT_GUEST_URL", "http://127.0.0.1:9")
    assert asyncio.run(verify()) == []


def test_a_guest_sees_a_clear_error_when_the_guest_server_is_down():
    async def verify():
        gateway = guest.GuestGateway(main.app, "http://127.0.0.1:9")
        async with AsyncClient(transport=ASGITransport(app=gateway), base_url="http://test") as web:
            response = await web.get("/runs/x", headers={"cookie": f"{guest.GUEST_COOKIE}={'g' * 40}"})
            assert response.status_code == 503

    asyncio.run(verify())


@pytest.mark.parametrize("change", [
    {"AGENT_RUN_DATABASE_URL": "postgresql://db"}, {"DATABASE_URL": "postgresql://db"}, {"REDIS_URL": "redis://db"},
    {"LANGFUSE_SECRET_KEY": "key"}, {"AGENT_STATE_PATH": "/tmp/state.sqlite3"}, {"AGENT_STATE_PATH": ""},
    {"AGENT_EXECUTION_MODE": "remote"}, {"LLM_PROVIDER": "openai"},
])
def test_the_guest_server_refuses_a_way_to_store_data(change):
    guest.require_isolation(ISOLATED)
    with pytest.raises(RuntimeError, match=next(iter(change))):
        guest.require_isolation({**ISOLATED, **change})


@dataclass
class Item:
    thread: UUID
    owner: str = "a"
    touched: float = 0
    active: bool = False


def test_guest_memory_is_limited():
    now = 10_000.0
    old, fresh, running = (Item(uuid4(), touched=age) for age in (1.0, now - 5, 1.0))
    running.active = True
    assert guest.threads_to_forget([old, fresh, running], now) == {old.thread}

    mine = [Item(uuid4(), touched=now - 100 + index) for index in range(guest.MAX_RUNS_PER_GUEST + 2)]
    assert guest.threads_to_forget(mine, now) == {mine[0].thread, mine[1].thread}
    everyone = [Item(uuid4(), owner=str(index), touched=now - 300 + index) for index in range(guest.MAX_RUNS + 1)]
    assert guest.threads_to_forget(everyone, now) == {everyone[0].thread}

    busy = [Item(uuid4(), active=True) for _ in range(guest.MAX_ACTIVE_PER_GUEST)]
    assert guest.over_limit(busy, "a") and not guest.over_limit(busy, "b")
