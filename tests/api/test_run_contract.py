import asyncio
import json
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from apps.api.fastapi.main import app, chat_agent


@pytest.fixture
def fake_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    chat_agent.cache_clear()
    yield
    chat_agent.cache_clear()


def test_fake_chat_streams_tool_result(fake_provider):
    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/runs", json={"kind": "chat", "prompt": "Count words in a b c"})
            assert response.status_code == 202
            run_id = response.json()["id"]
            events = await client.get(f"/runs/{run_id}/events")
            assert events.headers["content-type"].startswith("text/event-stream")
            last = [json.loads(row[6:]) for row in events.text.splitlines() if row.startswith("data: ")][-1]
            assert last["status"] == "completed"
            assert last["output"] == "Word count: 3."
            assert last["tools"] == ["count_words"]
            assert last["tool_results"] == ["3"]

    asyncio.run(verify())


def test_deep_agent_reports_todos_in_run_stream(fake_provider):
    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/runs", json={"kind": "chat", "prompt": "Plan a documentation update"})
            assert response.status_code == 202
            initial = response.json()
            assert initial["todos"] is None
            events = await client.get(f"/runs/{initial['id']}/events")
            final = [json.loads(row[6:]) for row in events.text.splitlines() if row.startswith("data: ")][-1]
            assert final["status"] == "completed"
            assert final["todos"][0] == {"content": "Review the current docs", "status": "in_progress"}
            assert [todo["status"] for todo in final["todos"]] == ["in_progress", "pending", "pending"]

    asyncio.run(verify())


def test_gallery_playback_continues_real_thread_without_duplicate_turns(fake_provider):
    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            request_id = str(uuid4())
            first = {"kind": "chat", "prompt": "Remember this document title: Backup handbook", "request_id": request_id}
            responses = await asyncio.gather(*(client.post("/runs", json=first) for _ in range(2)))
            assert all(response.status_code == 202 and response.json()["id"] == request_id for response in responses)
            await client.get(f"/runs/{request_id}/events")
            second = await client.post("/runs", json={
                "kind": "chat", "prompt": "Create a to-do list for the document we discussed.", "thread_id": request_id,
            })
            assert second.status_code == 202
            turn = second.json()
            assert turn["thread_id"] == request_id and turn["id"] != request_id
            events = await client.get(f"/runs/{turn['id']}/events")
            frames = [json.loads(row[6:]) for row in events.text.splitlines() if row.startswith("data: ")]
            assert frames[-1]["todos"][0]["content"] == "Review Backup handbook"
            assert any(frame["status"] == "running" and frame["todos"] for frame in frames)
            assert [frame["revision"] for frame in frames] == list(range(len(frames)))
            resumed = await client.get(f"/runs/{turn['id']}/events", headers={"Last-Event-ID": "1"})
            assert [json.loads(row[6:]) for row in resumed.text.splitlines() if row.startswith("data: ")] == frames[2:]
            retry = await client.post("/runs", json=first)
            assert retry.status_code == 202 and retry.json()["id"] == request_id
            third_prompt = "Mark the first task in that list complete and start the second."
            third = await client.post("/runs", json={"kind": "chat", "prompt": third_prompt, "thread_id": request_id})
            assert third.status_code == 202
            await client.get(f"/runs/{third.json()['id']}/events")
            progress = (await client.get(f"/runs/{third.json()['id']}")).json()
            assert [(todo["content"], todo["status"]) for todo in progress["todos"][:2]] == [
                ("Review Backup handbook", "completed"),
                ("Draft updates to Backup handbook", "in_progress"),
            ]
            checkpoint = await chat_agent().aget_state({"configurable": {"thread_id": request_id}})
            assert [message.text for message in checkpoint.values["messages"] if message.type == "human"] == [
                first["prompt"], turn["prompt"], third_prompt,
            ]

    asyncio.run(verify())


def test_missing_provider_configuration_returns_503(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    chat_agent.cache_clear()

    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/runs", json={"kind": "chat", "prompt": "Hello"})
            assert response.status_code == 503
            assert "OPENAI_API_KEY" in response.json()["detail"]

    asyncio.run(verify())


def test_workflow_plan_rejects_cycles_and_preserves_old_revisions(fake_provider):
    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            ids = [str(uuid4()) for _ in range(4)]
            tasks = [{"task_id": task_id, "content": f"Task {index}", "status": "pending"}
                     for index, task_id in enumerate(ids)]
            def dependencies(*pairs):
                return [{"from_task_id": ids[source], "to_task_id": ids[target]} for source, target in pairs]

            diamond = dependencies((0, 1), (0, 2), (1, 3), (2, 3))
            first = await client.post("/runs", json={
                "kind": "chat", "prompt": "hello", "workflow_tasks": tasks,
                "workflow_plan_update": {"expected_plan_revision": 0, "dependencies": diamond},
            })
            assert first.status_code == 202
            first_snapshot = first.json()
            route = f"/runs/{first_snapshot['id']}"
            await client.get(f"{route}/events")
            follow_up = {"kind": "chat", "prompt": "hello", "thread_id": first_snapshot["thread_id"]}
            for revision, edges, status in [
                (1, diamond + dependencies((3, 0)), 422),
                (1, dependencies((0, 0)), 422),
                (0, diamond, 409),
            ]:
                response = await client.post("/runs", json={**follow_up, "workflow_plan_update": {
                    "expected_plan_revision": revision, "dependencies": edges,
                }})
                assert response.status_code == status

            reordered = [{**tasks[1], "content": "Renamed task", "status": "in_progress"}, tasks[0], *tasks[2:]]
            second = await client.post("/runs", json={**follow_up, "workflow_tasks": reordered, "workflow_plan_update": {
                "expected_plan_revision": 1, "dependencies": diamond + dependencies((1, 2)),
            }})
            assert second.status_code == 202
            assert second.json()["workflow_plan"]["plan_revision"] == 2
            assert second.json()["workflow_tasks"][0]["task_id"] == ids[1]
            await client.get(f"/runs/{second.json()['id']}/events")
            replay = await client.get(f"{route}/events")
            frames = [json.loads(row[6:]) for row in replay.text.splitlines() if row.startswith("data: ")]
            assert all(frame["workflow_plan"]["plan_revision"] == 1 for frame in frames)
            assert all(len(frame["workflow_plan"]["dependencies"]) == 4 for frame in frames)

    asyncio.run(verify())


@pytest.mark.parametrize(("approved", "status", "output"), [
    (True, "completed", "one two"),
    (False, "rejected", ""),
])
def test_approval_and_reconnect(approved, status, output):
    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/runs", json={"kind": "pipeline", "prompt": "one   two"})
            assert response.status_code == 202
            route = f"/runs/{response.json()['id']}"
            async with asyncio.timeout(3):
                while (paused := (await client.get(route)).json())["status"] == "running":
                    await asyncio.sleep(0.01)
            assert paused["status"] == "waiting" and paused["approval"] == "one two"
            assert paused["workflow_draft"] == "one two"
            assert all(paused["workflow_nodes"][node] == "done" for node in ("draft", "extract", "validate"))
            assert paused["workflow_artifacts"]["draft.txt"] == "one two"
            assert (await client.post(f"{route}/resume", json={"approved": approved})).status_code == 202
            events = await client.get(f"{route}/events", headers={"Last-Event-ID": str(paused["revision"])})
            result = [json.loads(row[6:]) for row in events.text.splitlines() if row.startswith("data: ")][-1]
            assert result["revision"] > paused["revision"]
            assert result["status"] == status and result["output"] == output
            assert result["workflow_nodes"]["publish" if approved else "stop"] == "done"
            assert result["workflow_draft"] == "one two"
            assert result["workflow_logs"][-1]["node_id"] == ("result" if approved else "review")
            assert result["workflow_logs"][-1]["timestamp"]
            assert (await client.get(route)).json()["workflow_logs"] == result["workflow_logs"]
            replay = await client.get(f"{route}/events")
            snapshots = [json.loads(row[6:]) for row in replay.text.splitlines() if row.startswith("data: ")]
            assert [entry["revision"] for entry in snapshots] == list(range(result["revision"] + 1))
            for node in ("extract", "validate"):
                assert any(entry["workflow_nodes"].get(node) == "running" for entry in snapshots)
            assert (await client.post(f"{route}/resume", json={"approved": True})).status_code == 409

    asyncio.run(verify())


@pytest.mark.parametrize("approve", [True, False])
def test_chat_workflow_waits_for_approval_and_keeps_thread(fake_provider, approve):
    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            submission = {
                "kind": "chat", "prompt": "Plan and run a text review: first second third", "request_id": str(uuid4()),
            }
            response = await client.post("/runs", json=submission)
            assert response.status_code == 202
            original = response.json()
            route = f"/runs/{original['id']}"
            async with asyncio.timeout(5):
                while (pending := (await client.get(route)).json())["status"] == "running":
                    await asyncio.sleep(0.01)
            assert pending["status"] == "waiting", pending.get("error")
            assert pending["tools"] == ["write_todos", "propose_workflow"]
            assert len(pending["workflow_plan"]["dependencies"]) == 4
            root, left, right, join = [task["task_id"] for task in pending["workflow_tasks"]]
            assert set(pending["workflow_nodes"].values()) == {"pending"}
            assert not pending["workflow_results"]
            retry = await client.post("/runs", json=submission)
            assert retry.status_code == 202 and retry.json() == pending

            approval = {"approved": approve}
            attempts = await asyncio.gather(*(client.post(f"{route}/resume", json=approval) for _ in range(2)))
            assert sorted(response.status_code for response in attempts) == [202, 409]
            events = await client.get(f"{route}/events", headers={"Last-Event-ID": str(pending["revision"])})
            frames = [json.loads(row[6:]) for row in events.text.splitlines() if row.startswith("data: ")]
            assert all(frame["thread_id"] == original["thread_id"] and frame["id"] == original["id"] for frame in frames)
            final = frames[-1]
            assert final["workflow_plan"] == pending["workflow_plan"]
            if approve:
                assert final["status"] == "completed", final.get("error")
                assert any(frame["workflow_nodes"] == {
                    root: "done", left: "running", right: "running", join: "pending",
                } for frame in frames)
                assert final["workflow_results"][join] == {left: 3, right: "FIRST SECOND THIRD"}
                assert all(todo["status"] == "completed" for todo in final["todos"])
                checkpoint = await chat_agent().aget_state({"configurable": {"thread_id": original["thread_id"]}})
                assert checkpoint.values["todos"] == final["todos"]
                assert "FIRST SECOND THIRD" in checkpoint.values["messages"][-1].text
            else:
                assert final["status"] == "rejected"
                assert not final["workflow_results"]

            follow_up = await client.post("/runs", json={
                "kind": "chat", "prompt": "Hello", "thread_id": original["thread_id"],
            })
            assert follow_up.status_code == 202
            assert follow_up.json()["thread_id"] == original["thread_id"]
            await client.get(f"/runs/{follow_up.json()['id']}/events")

    asyncio.run(verify())
