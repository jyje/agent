import asyncio
import json
from uuid import UUID

import httpx
import httpx2

from apps.api.fastapi.main import app, runs


def test_session_openai_stream_uses_temporary_key_without_recording_it(monkeypatch):
    key = "sk-placeholder-for-local-transport"
    requests = []

    async def intercept(self, request, **kwargs):
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == f"Bearer {key}"
        body = json.loads(request.content)
        assert body["model"] == "gpt-5-mini"
        assert body["stream"]
        requests.append(body)
        lines = []
        for text in ("Test ", "response", ""):
            event = {
                "id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1,
                "model": "gpt-5-mini",
                "choices": [{"index": 0, "delta": {"content": text, "role": "assistant"},
                             "finish_reason": None if text else "stop"}],
            }
            lines.append(f"data: {json.dumps(event)}\n\n")
        return httpx2.Response(200, request=request, headers={"Content-Type": "text/event-stream"},
                              content="".join(lines) + "data: [DONE]\n\n")

    monkeypatch.setattr(httpx2.AsyncClient, "send", intercept)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://unused.invalid")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    async def verify():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            headers = {"X-Agent-Provider": "openai", "X-Agent-Key": key}
            created = await client.post("/runs", headers=headers, json={"kind": "chat", "prompt": "Hello"})
            assert created.status_code == 202
            run_id = created.json()["id"]
            response = await client.get(f"/runs/{run_id}/events")
            assert key not in response.text
            frames = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            assert frames[-1]["output"] == "Test response"
            assert frames[-1]["status"] == "completed"
            assert frames[-1]["model_label"] == "gpt-5-mini"
            assert len(requests) == 1

            assert runs[UUID(run_id)].model is None
            missing = await client.post("/runs", headers={"X-Agent-Provider": "openai"},
                                        json={"kind": "chat", "prompt": "Hello"})
            assert missing.status_code == 422

    asyncio.run(verify())


def test_fake_review_stream_reports_running_and_joined_output():
    async def verify():
        headers = {"X-Agent-Provider": "fake"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/runs", headers=headers, json={
                "kind": "chat", "prompt": "Plan and run an AI review: Verify the launch.",
            })
            path = "/runs/" + created.json()["id"]
            async with asyncio.timeout(5):
                while (plan := (await client.get(path)).json())["status"] == "running":
                    await asyncio.sleep(0.01)
            assert plan["status"] == "waiting"
            assert not plan["workflow_results"]
            wrong = await client.post(path + "/resume", json={"approved": True})
            assert wrong.status_code == 409
            accepted = await client.post(path + "/resume", headers=headers, json={"approved": True})
            assert accepted.status_code == 202
            response = await client.get(path + "/events")
            frames = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            _, count, review, join = [task["task_id"] for task in plan["workflow_tasks"]]
            assert any(frame["model_activity"] and frame["workflow_nodes"][review] == "running"
                       and frame["workflow_nodes"][join] == "pending" for frame in frames)
            final = frames[-1]
            assert final["status"] == "completed"
            assert final["workflow_results"][join] == {count: 3, review: final["workflow_brief"]}
            assert "Verify the launch." in final["workflow_brief"]

    asyncio.run(verify())


def test_openai_tool_plan_stops_for_approval_then_uses_the_same_provider(monkeypatch):
    """Exercise both streamed tool calls and the non-streamed model task over a stub transport."""
    key = "sk-local-approval-test"
    calls = []
    tasks = ["Normalize", "Count", "Review", "Join"]
    plan = [
        {"todo_index": 0, "handler": "normalize_text", "text": "Verify   the launch."},
        {"todo_index": 1, "handler": "count_words", "depends_on": [0]},
        {"todo_index": 2, "handler": "llm_review", "depends_on": [0]},
        {"todo_index": 3, "handler": "collect", "depends_on": [1, 2]},
    ]
    tools = [
        ("write_todos", {"todos": [{"content": task, "status": "pending"} for task in tasks]}),
        ("propose_workflow", {"steps": plan}),
    ]

    async def intercept(self, request, **kwargs):
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == f"Bearer {key}"
        body = json.loads(request.content)
        index = len(calls)
        calls.append(body)
        result = {"id": f"chatcmpl-test-{index}", "created": 1, "model": "gpt-5-mini"}
        if index == 3:
            assert not body.get("stream")
            assert body["messages"][-1]["content"] == "Review for clarity: Verify the launch."
            return httpx2.Response(200, request=request, json={
                **result, "object": "chat.completion", "choices": [{
                    "index": 0, "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "Specify which launch."},
                }],
            })
        assert body["stream"]
        if index < 2:
            name, arguments = tools[index]
            assert any(tool["function"]["name"] == name for tool in body["tools"])
            delta = {"role": "assistant", "tool_calls": [{
                "index": 0, "id": f"call_{index}", "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }]}
        else:
            delta = {"role": "assistant", "content": "Ready for review."}
        event = {**result, "object": "chat.completion.chunk", "choices": [{
            "index": 0, "delta": delta, "finish_reason": "tool_calls" if index < 2 else "stop",
        }]}
        return httpx2.Response(200, request=request, headers={"Content-Type": "text/event-stream"},
                               content=f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n")

    monkeypatch.setattr(httpx2.AsyncClient, "send", intercept)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    async def verify():
        headers = {"X-Agent-Provider": "openai", "X-Agent-Key": key}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/runs", headers=headers, json={
                "kind": "chat", "prompt": "Plan and run an AI review: Verify the launch.",
            })
            path = "/runs/" + created.json()["id"]
            async with asyncio.timeout(10):
                while (run := (await client.get(path)).json())["status"] == "running":
                    await asyncio.sleep(0.01)
            assert run["status"] == "waiting", run["error"]
            assert run["tools"] == ["write_todos", "propose_workflow"]
            assert len(calls) == 3
            approved = await client.post(path + "/resume", headers=headers, json={"approved": True})
            assert approved.status_code == 202
            events = await client.get(path + "/events")
            assert key not in events.text
            final = (await client.get(path)).json()
            assert final["status"] == "completed", final["error"]
            assert final["workflow_brief"] == "Specify which launch."
            assert len(calls) == 4

    asyncio.run(verify())
