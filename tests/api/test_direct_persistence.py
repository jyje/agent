"""Verify direct-mode API restart recovery, durable observations, and per-user access controls."""

import asyncio
import json
from uuid import UUID, uuid4

import httpx
import pytest

from apps.api.fastapi import main, observability, session_model
from apps.api.fastapi.main import app
from apps.api.fastapi.run_state import Snapshot


def make_client(**kwargs):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", **kwargs
    )


async def wait_until(client: httpx.AsyncClient, path: str, target_status: str):
    async with asyncio.timeout(10):
        while True:
            data = (await client.get(path)).raise_for_status().json()
            if data["status"] == target_status:
                return data
            await asyncio.sleep(0.02)


def simulate_direct_restart(db_path):
    """Drop all in-memory run, span, and agent caches and reopen the SQLite file."""
    main.runs.clear()
    observability.recent.clear()
    main.configure_direct_store(db_path)


def test_direct_restart_restores_conversations_approvals_and_observations(
    isolated_direct_store, monkeypatch
):
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    headers = {"x-agent-provider": "fake"}

    async def verify():
        crashed_id = uuid4()

        async with app.router.lifespan_context(app), make_client() as api:
            # Establish browser session principal via /sessions
            initial_sessions = (await api.get("/sessions")).raise_for_status().json()
            assert initial_sessions["sessions"] == []
            assert "agent_session" in api.cookies
            cookies = dict(api.cookies)

            # 1. Turn 1 of a multi-turn conversation + feedback rating
            turn1 = (
                await api.post(
                    "/runs",
                    headers=headers,
                    json={
                        "kind": "chat",
                        "prompt": "Remember this document title: Orbit Playbook",
                    },
                )
            ).raise_for_status().json()
            await api.get(f"/runs/{turn1['id']}/events")
            rating = (
                await api.post(f"/runs/{turn1['id']}/feedback", json={"value": 1})
            ).raise_for_status().json()
            assert rating == {"value": 1, "sync": "local"}

            # 2. Turn 2 on the same thread pauses for planned workflow approval
            turn2 = (
                await api.post(
                    "/runs",
                    headers=headers,
                    json={
                        "kind": "chat",
                        "thread_id": turn1["thread_id"],
                        "prompt": "Plan and run an AI review: Check durable checkpoints.",
                    },
                )
            ).raise_for_status().json()
            waiting_chat = await wait_until(api, f"/runs/{turn2['id']}", "waiting")

            # 3. Separate pipeline run pauses at LangGraph interrupt approval
            pipe = (
                await api.post(
                    "/runs",
                    headers={"x-agent-provider": "none"},
                    json={"kind": "pipeline", "prompt": "restart   draft"},
                )
            ).raise_for_status().json()
            waiting_pipe = await wait_until(api, f"/runs/{pipe['id']}", "waiting")
            assert waiting_pipe["approval"] == "restart draft"

            # 4. Simulate an in-flight 'running' run stranded when the process died
            owner_row = await main.store.get(UUID(turn1["id"]))
            await main.store.create(
                Snapshot(
                    id=crashed_id,
                    thread_id=crashed_id,
                    kind="chat",
                    prompt="In-flight before crash",
                ),
                follow_up=False,
                owner=owner_row.owner,
                check_model=False,
            )

        # Simulate a full FastAPI process restart against the same SQLite database
        simulate_direct_restart(isolated_direct_store)
        assert main.runs == {}
        assert observability.recent.read(turn2["trace_id"], turn2["id"]) == []

        async with app.router.lifespan_context(app), make_client(cookies=cookies) as api:
            # Stranded 'running' run was recovered to 'failed', while 'waiting' approvals survived
            crashed = (await api.get(f"/runs/{crashed_id}")).raise_for_status().json()
            assert crashed["status"] == "failed"
            assert "restarted" in crashed["error"]

            listed = (await api.get("/sessions")).raise_for_status().json()
            assert listed["ratings"][turn1["id"]] == {"value": 1, "sync": "local"}
            assert listed["stats"]["waiting"] == 2
            assert listed["stats"]["helpful"] == 1
            assert listed["stats"]["calls"] >= 2

            # Resume paused LangGraph pipeline checkpoint after restart
            pipe_path = f"/runs/{pipe['id']}"
            assert (await api.get(pipe_path)).raise_for_status().json()["status"] == "waiting"
            (
                await api.post(
                    f"{pipe_path}/resume",
                    headers={"x-agent-provider": "none"},
                    json={"approved": True},
                )
            ).raise_for_status()
            pipe_events = await api.get(
                f"{pipe_path}/events",
                headers={"Last-Event-ID": str(waiting_pipe["revision"])},
            )
            pipe_frames = [
                json.loads(line[6:])
                for line in pipe_events.text.splitlines()
                if line.startswith("data: ")
            ]
            assert pipe_frames[-1]["status"] == "completed"
            assert pipe_frames[-1]["output"] == "restart draft"
            pipe_obs = (await api.get(f"{pipe_path}/observability")).raise_for_status().json()
            pipe_spans = {s["name"]: s for s in pipe_obs["spans"]}
            assert pipe_spans["agent.approval"]["parent"] == pipe_spans["agent.run"]["id"]

            # Resume paused chat workflow proposal after restart
            chat_path = f"/runs/{turn2['id']}"
            assert (await api.get(chat_path)).raise_for_status().json() == waiting_chat
            (
                await api.post(
                    f"{chat_path}/resume", headers=headers, json={"approved": True}
                )
            ).raise_for_status()
            await api.get(
                f"{chat_path}/events",
                headers={"Last-Event-ID": str(waiting_chat["revision"])},
            )
            completed_chat = (await api.get(chat_path)).raise_for_status().json()
            assert completed_chat["status"] == "completed"
            assert "Check durable checkpoints." in completed_chat["workflow_brief"]

            # Pre-restart and post-restart spans + usage are intact
            chat_obs = (await api.get(f"{chat_path}/observability")).raise_for_status().json()
            span_names = {s["name"] for s in chat_obs["spans"]}
            assert {
                "POST /runs",
                "agent.run",
                "tool.write_todos",
                "tool.propose_workflow",
                "agent.approval",
                "task.llm_review",
                "model.generate",
            } <= span_names
            assert chat_obs["usage"]["calls"] >= 2

            # Turn 3 on the same thread remembers Turn 1's document title from SQLite checkpoint
            turn3 = (
                await api.post(
                    "/runs",
                    headers=headers,
                    json={
                        "kind": "chat",
                        "thread_id": turn1["thread_id"],
                        "prompt": "Create a to-do list for the document we discussed.",
                    },
                )
            ).raise_for_status().json()
            await api.get(f"/runs/{turn3['id']}/events")
            final_turn3 = (await api.get(f"/runs/{turn3['id']}")).raise_for_status().json()
            assert final_turn3["todos"][0]["content"] == "Review Orbit Playbook"

    asyncio.run(verify())


def test_browser_sessions_isolate_runs_threads_approvals_and_observations():
    headers = {"x-agent-provider": "fake"}

    async def verify():
        async with (
            app.router.lifespan_context(app),
            make_client() as user_a,
            make_client() as user_b,
            make_client() as anonymous,
        ):
            await user_a.get("/sessions")
            await user_b.get("/sessions")
            assert user_a.cookies["agent_session"] != user_b.cookies["agent_session"]

            created = (
                await user_a.post(
                    "/runs",
                    headers=headers,
                    json={"kind": "pipeline", "prompt": "private   draft", "request_id": str(uuid4())},
                )
            ).raise_for_status().json()
            run_id = created["id"]
            await wait_until(user_a, f"/runs/{run_id}", "waiting")

            chat_run = (
                await user_a.post(
                    "/runs",
                    headers=headers,
                    json={"kind": "chat", "prompt": "Count words in one two three"},
                )
            ).raise_for_status().json()
            await user_a.get(f"/runs/{chat_run['id']}/events")
            (
                await user_a.post(f"/runs/{chat_run['id']}/feedback", json={"value": 1})
            ).raise_for_status()

            # User B and anonymous caller cannot see or mutate User A's runs, threads, or observations
            for intruder in (user_b, anonymous):
                assert (await intruder.get(f"/runs/{run_id}")).status_code == 404
                assert (await intruder.get(f"/runs/{run_id}/events")).status_code == 404
                assert (
                    await intruder.post(f"/runs/{run_id}/resume", json={"approved": True})
                ).status_code == 404
                assert (await intruder.post(f"/runs/{run_id}/cancel")).status_code == 404
                assert (await intruder.get(f"/runs/{chat_run['id']}/observability")).status_code == 404
                assert (
                    await intruder.post(f"/runs/{chat_run['id']}/feedback", json={"value": 0})
                ).status_code == 404
                assert (
                    await intruder.post(
                        "/runs",
                        headers=headers,
                        json={
                            "kind": "chat",
                            "thread_id": chat_run["thread_id"],
                            "prompt": "Hijack thread",
                        },
                    )
                ).status_code == 404
                assert (
                    await intruder.post(
                        "/runs",
                        headers=headers,
                        json={
                            "kind": "pipeline",
                            "prompt": "private   draft",
                            "request_id": run_id,
                        },
                    )
                ).status_code == 409

            b_sessions = (await user_b.get("/sessions")).raise_for_status().json()
            assert b_sessions["sessions"] == []
            assert b_sessions["ratings"] == {}
            assert b_sessions["stats"]["runs"] == 0
            assert b_sessions["stats"]["calls"] == 0

            a_sessions = (await user_a.get("/sessions")).raise_for_status().json()
            assert len(a_sessions["sessions"]) == 2
            assert a_sessions["stats"]["waiting"] == 1
            assert a_sessions["stats"]["helpful"] == 1

    asyncio.run(verify())


def test_configured_user_tokens_enforce_authentication_and_grant_isolation(
    isolated_direct_store, monkeypatch
):
    monkeypatch.setenv("AGENT_USER_TOKENS", "alice=token-alice-123,bob=token-bob-456")

    class StubCodex:
        async def login(self):
            return "https://auth.openai.com/codex/device", "ALICE-CODE"

        async def authorize(self):
            return None

        async def models(self):
            return {"codex-m1": "Codex M1"}

        async def close(self):
            return None

    monkeypatch.setattr(session_model, "Codex", lambda *a, **kw: StubCodex())

    async def verify():
        async with (
            app.router.lifespan_context(app),
            make_client() as alice,
            make_client(headers={"Authorization": "Bearer token-bob-456"}) as bob,
            make_client() as unauth,
        ):
            # Health stays open for probes; default reports auth requirement
            assert (await unauth.get("/health")).status_code == 200
            info = (await unauth.get("/providers/default")).raise_for_status().json()
            assert info["auth_required"] is True and info["authenticated"] is False

            # Unauthenticated access is rejected across protected endpoints
            assert (await unauth.get("/sessions")).status_code == 401
            assert (
                await unauth.post("/runs", json={"kind": "pipeline", "prompt": "blocked"})
            ).status_code == 401
            assert (await unauth.post("/auth/session", json={"token": "wrong"})).status_code == 401

            # Alice logs in via /auth/session cookie
            login = (
                await alice.post("/auth/session", json={"token": "token-alice-123"})
            ).raise_for_status().json()
            assert login == {"authenticated": True, "user": "alice", "guest": False}

            # The cookie is Secure only when the browser reached the proxy over HTTPS
            for proto, secure in (("https", True), ("http", False)):
                headers = {"x-forwarded-proto": proto}
                signed_in = await unauth.post(
                    "/auth/session", headers=headers, json={"token": "token-alice-123"}
                )
                assert ("; Secure" in signed_in.headers["set-cookie"]) is secure
                signed_out = await unauth.post("/auth/logout", headers=headers)
                assert ("; Secure" in signed_out.headers["set-cookie"]) is secure
            unauth.cookies.clear()

            alice_run = (
                await alice.post(
                    "/runs",
                    headers={"x-agent-provider": "fake"},
                    json={"kind": "chat", "prompt": "Count words in alpha beta"},
                )
            ).raise_for_status().json()
            await alice.get(f"/runs/{alice_run['id']}/events")

            # Alice starts a device grant; Bob cannot inspect or use Alice's grant handle
            grant = (await alice.post("/providers/codex/device")).raise_for_status().json()
            await asyncio.sleep(0)
            assert (
                await alice.post(
                    "/providers/device/status", headers={"x-agent-key": grant["handle"]}
                )
            ).status_code == 200
            assert (
                await bob.post(
                    "/providers/device/status", headers={"x-agent-key": grant["handle"]}
                )
            ).status_code == 410
            assert (
                await bob.post(
                    "/runs",
                    headers={
                        "x-agent-provider": "codex",
                        "x-agent-key": grant["handle"],
                        "x-agent-model": "codex-m1",
                    },
                    json={"kind": "chat", "prompt": "steal grant"},
                )
            ).status_code == 403

            # Bob cannot read Alice's run
            assert (await bob.get(f"/runs/{alice_run['id']}")).status_code == 404
            alice_cookies = dict(alice.cookies)

        # Alice's cookie session and run survive a direct-mode restart
        simulate_direct_restart(isolated_direct_store)
        async with app.router.lifespan_context(app), make_client(cookies=alice_cookies) as alice:
            sessions = (await alice.get("/sessions")).raise_for_status().json()
            assert sessions["user"] == "alice"
            assert len(sessions["sessions"]) == 1
            assert sessions["sessions"][0]["runs"] == [alice_run["id"]]

            # Logout revokes the server-side session immediately
            await alice.post("/auth/logout")
            assert (await alice.get("/sessions")).status_code == 401

    asyncio.run(verify())


def test_observability_overview_lists_sessions_traces_and_spans(isolated_direct_store, monkeypatch):
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    headers = {"x-agent-provider": "fake"}

    async def verify():
        async with app.router.lifespan_context(app), make_client() as api:
            await api.get("/sessions")
            first = (await api.post("/runs", headers=headers, json={
                "kind": "chat", "prompt": "Count words in one two three"})).raise_for_status().json()
            await wait_until(api, f"/runs/{first['id']}", "completed")
            second = (await api.post("/runs", headers=headers, json={
                "kind": "chat", "thread_id": first["thread_id"], "prompt": "Count words in four five"}
            )).raise_for_status().json()
            await wait_until(api, f"/runs/{second['id']}", "completed")
            other = (await api.post("/runs", headers=headers, json={
                "kind": "chat", "prompt": "Count words in solo"})).raise_for_status().json()
            await wait_until(api, f"/runs/{other['id']}", "completed")

            await api.post(f"/runs/{first['id']}/feedback", json={"value": 1})
            overview = (await api.get("/observability")).raise_for_status().json()
            sessions = {row["id"]: row for row in overview["sessions"]}
            assert set(sessions) == {first["thread_id"], other["thread_id"]}
            assert sessions[first["thread_id"]]["traces"] == 2
            assert sessions[first["thread_id"]]["usage"]["calls"] >= 2
            traces = {row["id"]: row for row in overview["traces"]}
            assert set(traces) == {first["id"], second["id"], other["id"]}
            assert traces[first["id"]]["session"] == first["thread_id"]
            assert traces[first["id"]]["spans"] > 0 and traces[first["id"]]["latency_ms"] > 0
            assert traces[first["id"]]["model"] == "FakeLLM"
            assert traces[first["id"]]["rating"] == 1
            types = {span["type"] for span in overview["spans"] if span["trace"] == first["id"]}
            assert {"generation", "tool", "span"} <= types

            # After a restart the persisted rows alone rebuild the same overview.
            simulate_direct_restart(isolated_direct_store)
            async with make_client(cookies=dict(api.cookies)) as again:
                restored = (await again.get("/observability")).raise_for_status().json()
            assert {row["id"] for row in restored["traces"]} == set(traces)
            assert len(restored["spans"]) == len(overview["spans"])

            # Another browser sees none of it.
            async with make_client() as stranger:
                await stranger.get("/sessions")
                assert (await stranger.get("/observability")).json() == {"sessions": [], "traces": [], "spans": []}

    asyncio.run(verify())


def test_session_rename_pin_and_delete_persist(isolated_direct_store):
    async def verify():
        async with make_client() as api:
            await api.get("/sessions")
            headers = {"x-agent-provider": "fake"}
            first = (
                await api.post("/runs", headers=headers, json={"kind": "chat", "prompt": "First chat"})
            ).raise_for_status().json()
            await api.get(f"/runs/{first['id']}/events")
            second = (
                await api.post("/runs", headers=headers, json={"kind": "chat", "prompt": "Second chat"})
            ).raise_for_status().json()
            await api.get(f"/runs/{second['id']}/events")

            # Rename and pin the older session so it moves to the top.
            (
                await api.patch(
                    f"/sessions/{first['thread_id']}",
                    json={"title": "Pinned planning", "pinned": True},
                )
            ).raise_for_status()

            cookies = dict(api.cookies)

        simulate_direct_restart(isolated_direct_store)

        async with make_client(cookies=cookies) as after:
            listed = (await after.get("/sessions")).raise_for_status().json()["sessions"]
            assert [s["id"] for s in listed] == [first["thread_id"], second["thread_id"]]
            assert listed[0]["title"] == "Pinned planning"
            assert listed[0]["pinned"] is True

            # Delete the pinned session and verify it stays deleted.
            (await after.delete(f"/sessions/{first['thread_id']}")).raise_for_status()
            remaining = (await after.get("/sessions")).raise_for_status().json()["sessions"]
            assert [s["id"] for s in remaining] == [second["thread_id"]]

    asyncio.run(verify())


def test_run_metrics_and_checkpoint_session_fork(isolated_direct_store):
    async def verify():
        async with make_client() as api:
            await api.get("/sessions")
            headers = {"x-agent-provider": "fake"}
            turn1 = (
                await api.post("/runs", headers=headers, json={"kind": "chat", "prompt": "Count words in alpha beta"})
            ).raise_for_status().json()
            await api.get(f"/runs/{turn1['id']}/events")
            turn1_done = (await api.get(f"/runs/{turn1['id']}")).raise_for_status().json()

            # Trace-end metadata and checkpoint ID are persisted directly on Snapshot.
            assert turn1_done["metrics"]["latency_ms"] >= 0
            assert turn1_done["metrics"]["total_tokens"] > 0
            assert turn1_done["metrics"]["tps"] is not None
            assert turn1_done["checkpoint_id"]

            turn2 = (
                await api.post(
                    "/runs",
                    headers=headers,
                    json={
                        "kind": "chat",
                        "thread_id": turn1["thread_id"],
                        "prompt": "Second turn on original",
                    },
                )
            ).raise_for_status().json()
            await api.get(f"/runs/{turn2['id']}/events")

            # Fork from turn 1's checkpoint (excluding turn 2).
            forked = (
                await api.post(
                    f"/sessions/{turn1['thread_id']}/fork",
                    json={"run_id": turn1["id"], "title": "Branched from turn 1"},
                )
            ).raise_for_status().json()
            fork_thread = forked["session_id"]
            assert fork_thread != turn1["thread_id"]
            assert len(forked["runs"]) == 1
            assert forked["checkpoint_id"] == turn1_done["checkpoint_id"]

            # Continue chatting on the forked thread without mutating the original thread.
            branch_turn = (
                await api.post(
                    "/runs",
                    headers=headers,
                    json={
                        "kind": "chat",
                        "thread_id": fork_thread,
                        "prompt": "Divergent follow-up",
                    },
                )
            ).raise_for_status().json()
            await api.get(f"/runs/{branch_turn['id']}/events")

            sessions = {
                s["id"]: s for s in (await api.get("/sessions")).raise_for_status().json()["sessions"]
            }
            assert len(sessions[turn1["thread_id"]]["runs"]) == 2
            assert len(sessions[fork_thread]["runs"]) == 2
            assert sessions[fork_thread]["title"] == "Branched from turn 1"
            assert sessions[fork_thread]["forked_from"] == turn1["thread_id"]

    asyncio.run(verify())


def test_get_session_detail_returns_state_messages_and_enforces_access(
    isolated_direct_store, monkeypatch
):
    monkeypatch.setenv("AGENT_USER_TOKENS", "alice=token-alice,bob=token-bob")

    async def verify():
        async with (
            app.router.lifespan_context(app),
            make_client(headers={"Authorization": "Bearer token-alice"}) as alice,
            make_client(headers={"Authorization": "Bearer token-bob"}) as bob,
            make_client() as unauth,
        ):
            first = (
                await alice.post(
                    "/runs",
                    headers={"x-agent-provider": "fake"},
                    json={"kind": "chat", "prompt": "Count words in alpha beta"},
                )
            ).raise_for_status().json()
            await alice.get(f"/runs/{first['id']}/events")
            thread_id = first["thread_id"]

            second = (
                await alice.post(
                    "/runs",
                    headers={"x-agent-provider": "fake"},
                    json={
                        "kind": "chat",
                        "thread_id": thread_id,
                        "prompt": "Count words in gamma delta epsilon",
                    },
                )
            ).raise_for_status().json()
            await alice.get(f"/runs/{second['id']}/events")

            # Authorized owner gets full session detail with OTel/Langfuse-compatible state.messages & tools
            detail = (await alice.get(f"/sessions/{thread_id}")).raise_for_status().json()
            assert detail["session"]["id"] == thread_id
            assert len(detail["runs"]) == 2
            assert detail["state"]["checkpoint_id"]
            messages = detail["state"]["messages"]
            roles = [m["role"] for m in messages]
            assert "user" in roles and "assistant" in roles and "tool" in roles
            assert any("alpha beta" in str(m["content"]) for m in messages if m["role"] == "user")
            assert any(
                "gamma delta epsilon" in str(m["content"])
                for m in messages
                if m["role"] == "user"
            )
            tool_call_msgs = [m for m in messages if m["role"] == "assistant" and m.get("tool_calls")]
            assert tool_call_msgs
            first_call = tool_call_msgs[0]["tool_calls"][0]
            assert first_call["type"] == "function"
            assert first_call["function"]["name"] == "count_words"
            assert isinstance(first_call["function"]["arguments"], str)
            assert any(t["name"] == "count_words" and t["output"] is not None for t in detail["state"]["tools"])

            # Unauthenticated user is rejected; another user or unknown ID gets 404
            assert (await unauth.get(f"/sessions/{thread_id}")).status_code == 401
            assert (await bob.get(f"/sessions/{thread_id}")).status_code == 404
            assert (
                await alice.get("/sessions/00000000-0000-0000-0000-000000000000")
            ).status_code == 404

        # State messages survive a direct-mode restart
        simulate_direct_restart(isolated_direct_store)
        async with (
            app.router.lifespan_context(app),
            make_client(headers={"Authorization": "Bearer token-alice"}) as alice,
        ):
            restored = (await alice.get(f"/sessions/{thread_id}")).raise_for_status().json()
            assert len(restored["runs"]) == 2
            assert len(restored["state"]["messages"]) >= 4

    asyncio.run(verify())


def test_reasoning_streams_incrementally_and_persists_in_session_detail(isolated_direct_store):
    from apps.api.fastapi.device_models import _extract_json_string_field

    assert _extract_json_string_field('{"text": "Hello\\nwor', "text") == "Hello\nwor"
    assert _extract_json_string_field('{"text": "Done", "tool": ""}', "text") == "Done"

    async def verify():
        async with app.router.lifespan_context(app), make_client() as api:
            await api.get("/sessions")
            started = (
                await api.post(
                    "/runs",
                    headers={"x-agent-provider": "fake"},
                    json={"kind": "chat", "prompt": "Think through the streaming rollout tradeoffs"},
                )
            ).raise_for_status().json()
            events_resp = await api.get(f"/runs/{started['id']}/events")
            assert events_resp.status_code == 200
            snapshots = [
                json.loads(line.removeprefix("data: "))
                for line in events_resp.text.splitlines()
                if line.startswith("data: ")
            ]
            assert any(s.get("reasoning_active") is True and s.get("reasoning") for s in snapshots)
            final = snapshots[-1]
            assert final["status"] == "completed"
            assert final["reasoning_active"] is False
            assert final["reasoning"] and final["output"]
            assert final["reasoning_duration_ms"] is not None

            detail = (await api.get(f"/sessions/{started['thread_id']}")).raise_for_status().json()
            assert any(
                m["role"] == "assistant" and m.get("reasoning")
                for m in detail["state"]["messages"]
            )

    asyncio.run(verify())


def test_auto_session_title_summarizes_first_utterance_and_respects_manual_rename(
    isolated_direct_store,
):
    assert main._clean_session_title('  "LAN 배포 가이드 정리." \nextra') == "LAN 배포 가이드 정리"
    assert (
        main._fallback_session_title(
            "[Attached file: notes.md] 첫 번째 문장으로 요약됩니다. 두 번째 문장은 제외됩니다."
        )
        == "첫 번째 문장으로 요약됩니다"
    )

    async def verify():
        async with app.router.lifespan_context(app), make_client() as api:
            await api.get("/sessions")
            started = (
                await api.post(
                    "/runs",
                    headers={"x-agent-provider": "fake"},
                    json={
                        "kind": "chat",
                        "prompt": "Count words in alpha beta. And ignore the second sentence for the title.",
                    },
                )
            ).raise_for_status().json()
            await api.get(f"/runs/{started['id']}/events")
            if main._title_tasks:
                await asyncio.gather(*list(main._title_tasks))

            sessions = {
                s["id"]: s
                for s in (await api.get("/sessions")).raise_for_status().json()["sessions"]
            }
            assert sessions[started["thread_id"]]["title"] == "Count words in alpha beta"

            # Manual rename is preserved and never overwritten by set_session_title_if_empty
            (
                await api.patch(
                    f"/sessions/{started['thread_id']}",
                    json={"title": "Custom user title"},
                )
            ).raise_for_status()
            assert main.store is not None
            saved = await main.store.set_session_title_if_empty(
                UUID(started["thread_id"]),
                owner=main.runs[UUID(started["id"])].owner,
                title="Should not overwrite",
            )
            assert saved is False
            after = {
                s["id"]: s
                for s in (await api.get("/sessions")).raise_for_status().json()["sessions"]
            }
            assert after[started["thread_id"]]["title"] == "Custom user title"

    asyncio.run(verify())


def test_legacy_orbit_data_dir_and_cookie_migrate_cleanly(tmp_path):
    from apps.api.fastapi.device_store import migrate_legacy_data_dir

    legacy = tmp_path / "agent-orbit"
    target = tmp_path / "agent"
    (legacy / "auth" / "codex").mkdir(parents=True)
    (legacy / "providers.json").write_text('{"providers": []}')
    (legacy / "auth" / "codex" / "auth.json").write_text('{"ok": true}')

    migrate_legacy_data_dir(target, legacy)
    assert (target / "providers.json").read_text() == '{"providers": []}'
    assert (target / "auth" / "codex" / "auth.json").read_text() == '{"ok": true}'
    assert not legacy.exists()


def test_production_requires_nonempty_auth(monkeypatch):
    monkeypatch.setenv("AGENT_REQUIRE_AUTH", "1")
    monkeypatch.setenv("AGENT_USER_TOKENS", "{}")
    monkeypatch.delenv("AGENT_API_TOKEN", raising=False)

    async def startup():
        async with main.lifespan(app):
            pytest.fail("Unexpected anonymous startup")

    with pytest.raises(RuntimeError, match="AGENT_USER_TOKENS"):
        asyncio.run(startup())
