"""The Gallery Tests tab runs in its own workspace and leaves no trace outside it."""

import asyncio
import json
import re
from pathlib import Path

import pytest
from agent_workbench_core.fake_llm import RENDER_REPLIES
from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from apps.api.fastapi.main import app
from apps.api.fastapi.observability import SharedSpans, recent

TESTS = {"x-agent-provider": "fake", "x-agent-workspace": "tests"}


@pytest.fixture
def exported():
    """What Langfuse would receive."""
    sink = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(recent)
    provider.add_span_processor(SharedSpans(sink))

    def spans():
        provider.force_flush()
        return sink.get_finished_spans()

    yield provider.get_tracer("test"), spans
    provider.shutdown()


async def finish(api, prompt, headers):
    run = (await api.post("/runs", json={"kind": "chat", "prompt": prompt}, headers=headers)).raise_for_status().json()
    events = await api.get(f"/runs/{run['id']}/events", headers=headers)
    return [json.loads(line[6:]) for line in events.text.splitlines() if line.startswith("data: ")]


def test_test_runs_stay_in_their_own_workspace(monkeypatch, exported):
    tracer, spans = exported

    async def verify():
        async with app.router.lifespan_context(app), AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as api:
            monkeypatch.setattr(app.state, "tracer", tracer)
            mine = {"authorization": "Bearer someone"}
            other = {"authorization": "Bearer someone-else"}
            run = (await finish(api, "Rendering test: table", {**mine, **TESTS}))[-1]
            assert run["status"] == "completed" and run["output"] == RENDER_REPLIES["table"]
            path = f"/runs/{run['id']}"

            # The test workspace shows the run with its spans. Nobody's normal view does.
            seen = (await api.get("/observability", headers={**mine, **TESTS})).json()
            assert [row["id"] for row in seen["traces"]] == [run["id"]]
            assert {"POST /runs", "agent.run", "model.generate"} <= {row["name"] for row in seen["spans"]}
            for headers in (mine, {**other, **TESTS}, other):
                assert (await api.get("/observability", headers=headers)).json()["traces"] == []
                assert (await api.get("/sessions", headers=headers)).json()["sessions"] == []
                for url in (path, path + "/events", path + "/observability"):
                    assert (await api.get(url, headers=headers)).status_code == 404
                assert (await api.delete(f"/sessions/{run['thread_id']}", headers=headers)).status_code == 404
            assert spans() == ()

            # A normal run is still exported and does not show up among the tests.
            await finish(api, "hello", {**mine, "x-agent-provider": "fake"})
            assert {"POST /runs", "agent.run", "model.generate"} <= {span.name for span in spans()}
            assert len((await api.get("/observability", headers={**mine, **TESTS})).json()["traces"]) == 1

            assert (await api.delete(f"/sessions/{run['thread_id']}", headers={**mine, **TESTS})).status_code == 200
            assert (await api.get("/observability", headers={**mine, **TESTS})).json()["traces"] == []

    asyncio.run(verify())


def test_test_workspace_accepts_only_the_offline_model():
    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
            body = {"kind": "chat", "prompt": "hello"}
            for provider in ({}, {"x-agent-provider": "openai"}):
                rejected = await api.post("/runs", json=body, headers={"x-agent-workspace": "tests", **provider})
                assert rejected.status_code == 422
            unknown = await api.post("/runs", json=body, headers={**TESTS, "x-agent-workspace": "hidden"})
            assert unknown.status_code == 422

    asyncio.run(verify())


def test_every_gallery_test_has_a_fixed_reply():
    source = Path("packages/api-client/gallery-tests.ts").read_text()
    prompts = re.findall(r'prompt: "Rendering test: ([^"]+)"', source)
    assert sorted(prompts) == sorted(RENDER_REPLIES)
