"""Tests for ExecutionRuntime parity (Local vs RemoteGraph), catalog merging, and depth cap."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from agent_workbench_core import DISCOVERY_DEPTH_HEADER, MAX_DISCOVERY_DEPTH, compute_config_hash
from apps.api.fastapi.aegra_runtime import AegraRuntime
from apps.api.fastapi.execution_runtime import (
    StreamTracker,
    apply_chat_message_delta,
    apply_chat_updates,
    build_run_metrics,
    normalize_execution_mode,
)
from apps.api.fastapi.main import Run, app
from apps.api.fastapi.run_state import Snapshot, _aggregate_sessions, build_overview, run_usage


def test_normalize_execution_mode_accepts_canonical_and_legacy_names():
    assert normalize_execution_mode("local") == "local"
    assert normalize_execution_mode("direct") == "local"
    assert normalize_execution_mode("remote") == "remote"
    assert normalize_execution_mode("aegra") == "remote"
    assert normalize_execution_mode(None) == "local"
    try:
        normalize_execution_mode("invalid")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for invalid mode")


def _make_run(provider="openai", model_label="gpt-5-mini", effort="medium"):
    run_id = uuid4()
    snap = Snapshot(
        id=run_id,
        thread_id=run_id,
        kind="chat",
        prompt="Think carefully and count words",
        provider=provider,
        model_label=model_label,
        effort=effort,
    )
    run = Run(snap)

    async def update(**changes):
        run.snapshot = run.snapshot.advance(**changes)

    run.update = update  # type: ignore[method-assign]
    return run


def test_shared_stream_helpers_produce_identical_state_for_local_and_remote():
    async def verify():
        local_run = _make_run()
        remote_run = _make_run()
        local_tracker = StreamTracker(started=time.perf_counter())
        remote_tracker = StreamTracker(started=time.perf_counter())

        # Reasoning delta
        await apply_chat_message_delta(
            local_run,
            AIMessageChunk(content="", additional_kwargs={"reasoning_content": "Step 1. "}),
            local_tracker,
        )
        await apply_chat_message_delta(
            remote_run,
            {"type": "AIMessageChunk", "content": "", "additional_kwargs": {"reasoning_content": "Step 1. "}},
            remote_tracker,
        )
        assert local_run.snapshot.reasoning == remote_run.snapshot.reasoning == "Step 1. "
        assert local_run.snapshot.reasoning_active is True
        assert remote_run.snapshot.reasoning_active is True

        # Answer delta closes reasoning and sets TTFT
        await apply_chat_message_delta(local_run, AIMessageChunk(content="Done."), local_tracker)
        await apply_chat_message_delta(
            remote_run, {"type": "AIMessageChunk", "content": "Done."}, remote_tracker
        )
        assert local_run.snapshot.output == remote_run.snapshot.output == "Done."
        assert local_run.snapshot.reasoning_active is False
        assert remote_run.snapshot.reasoning_active is False
        assert local_tracker.first_token_at is not None
        assert remote_tracker.first_token_at is not None

        # Tool update parity (LangChain ToolMessage vs remote serialized dict)
        await apply_chat_updates(
            local_run,
            {"tools": {"messages": [ToolMessage(content="3", name="count_words", tool_call_id="c1")]}},
        )
        await apply_chat_updates(
            remote_run,
            {"tools": {"messages": [{"type": "tool", "name": "count_words", "content": "3"}]}},
        )
        assert local_run.snapshot.tools == remote_run.snapshot.tools == ["count_words"]
        assert local_run.snapshot.tool_results == remote_run.snapshot.tool_results == ["3"]

        # Metrics parity from AI message usage_metadata (remote has no local ToolSpans)
        ai_msg = AIMessage(
            content="Done.",
            usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
        )
        metrics = build_run_metrics(remote_run, remote_tracker, messages=[ai_msg])
        assert metrics.input_tokens == 100
        assert metrics.output_tokens == 20
        assert metrics.total_tokens == 120
        assert metrics.calls == 1
        assert metrics.tool_calls == 1
        assert metrics.ttft_ms is not None
        assert metrics.tps is not None

    asyncio.run(verify())


def test_remote_metrics_cover_one_turn_and_name_the_model_that_answered():
    # The user picked no model, so the run itself does not name one.
    run = _make_run(provider=None, model_label=None)
    tracker = StreamTracker(started=0.0)

    def answer(text, tokens, model):
        return {
            "type": "ai", "content": text, "response_metadata": {"model_name": model},
            "usage_metadata": {"input_tokens": tokens, "output_tokens": 5, "total_tokens": tokens + 5},
        }

    thread = [
        {"type": "human", "content": "first"}, answer("one", 100, "model-a"),
        {"type": "human", "content": "second"}, answer("", 200, "model-b"),
        {"type": "tool", "name": "count_words", "content": "3", "tool_call_id": "c1"},
        answer("two", 300, "model-b"),
    ]
    metrics = build_run_metrics(run, tracker, messages=thread)
    assert (metrics.calls, metrics.input_tokens, metrics.output_tokens) == (2, 500, 10)
    assert metrics.model == "model-b"

    # With no spans from the remote server, every view falls back to these metrics.
    snapshot = run.snapshot.model_copy(update={"metrics": metrics, "status": "completed"})
    api_span = {"id": "1", "name": "agent.run", "duration_ms": 1}
    row = build_overview([(snapshot, None)], [(str(snapshot.id), 1, api_span)]).traces[0]
    assert (row.model, row.usage.calls, row.usage.total_tokens) == ("model-b", 2, 510)
    stats = _aggregate_sessions(
        [(str(snapshot.id), str(snapshot.thread_id), snapshot, None, None)],
        [(str(snapshot.id), api_span)], None,
    ).stats
    assert (stats.calls, stats.total_tokens) == (2, 510)

    # Spans that recorded the calls win, so nothing is counted twice.
    span = {**api_span, "inference": {"input_tokens": 7, "output_tokens": 1}}
    assert run_usage(snapshot, [span]).total_tokens == 8


def test_aegra_runtime_forwards_trace_headers_model_configurable_and_forks():
    captured: dict = {}

    class FakeThreads:
        async def create(self, **kwargs):
            captured["created_thread"] = kwargs

        async def get_state(self, thread_id, checkpoint_id=None):
            captured["get_state"] = (thread_id, checkpoint_id)
            return {
                "values": {
                    "messages": [
                        {"type": "human", "content": "hi"},
                        {"type": "tool", "name": "count_words", "content": "3", "tool_call_id": "tc1"},
                        {
                            "type": "ai",
                            "content": "Remote answer",
                            "additional_kwargs": {"reasoning_content": "Remote thought"},
                            "usage_metadata": {"input_tokens": 50, "output_tokens": 10, "total_tokens": 60},
                        },
                    ]
                },
                "checkpoint": {"checkpoint_id": "cp-remote-1"},
                "tasks": [],
            }

    class FakeRuns:
        async def create(self, thread_id, graph_id, **kwargs):
            captured["run_create"] = {"thread_id": thread_id, "graph_id": graph_id, **kwargs}
            return {"run_id": "remote-run-1"}

        async def join_stream(self, thread_id, run_id, **kwargs):
            captured["join_stream_headers"] = kwargs.get("headers")
            yield SimpleNamespace(
                event="messages",
                data=[{"type": "AIMessageChunk", "content": "", "additional_kwargs": {"reasoning_content": "Remote thought"}}],
            )
            yield SimpleNamespace(
                event="updates",
                data={"tools": {"messages": [{"type": "tool", "name": "count_words", "content": "3"}]}},
            )
            yield SimpleNamespace(
                event="messages",
                data=[{"type": "AIMessageChunk", "content": "Remote answer"}],
            )

        async def get(self, thread_id, run_id):
            return {"status": "success"}

    class FakeGraph:
        def __init__(self):
            self.seeded = None

        async def aupdate_state(self, config, values):
            self.seeded = (config, values)
            captured["seeded"] = (config, values)

    runtime = AegraRuntime("http://aegra.internal:2026", api_key="srv-key")
    runtime.client = SimpleNamespace(threads=FakeThreads(), runs=FakeRuns())  # type: ignore[assignment]
    runtime.remote_graph = lambda graph_id, headers=None: FakeGraph()  # type: ignore[method-assign]

    run = _make_run(provider="prov_shared01", model_label="gpt-5-mini", effort="high")
    run.trace_headers = {"traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"}
    titled: list[str] = []

    async def verify():
        await runtime.execute(
            run,
            {"messages": [{"role": "user", "content": "hi"}]},
            None,
            None,
            schedule_auto_title=lambda r: titled.append(str(r.snapshot.id)),
        )
        cfg = captured["run_create"]["config"]["configurable"]
        assert cfg == {"provider": "prov_shared01", "model": "gpt-5-mini", "effort": "high"}
        assert "api_key" not in cfg
        run.snapshot = run.snapshot.model_copy(update={"surfaces": True})
        assert runtime._model_configurable(run) == {**cfg, "surfaces": True}
        assert captured["run_create"]["headers"] == run.trace_headers
        assert captured["join_stream_headers"] == run.trace_headers
        assert run.snapshot.status == "completed"
        assert run.snapshot.reasoning == "Remote thought"
        assert run.snapshot.reasoning_active is False
        assert run.snapshot.output == "Remote answer"
        assert run.snapshot.tools == ["count_words"]
        assert run.snapshot.checkpoint_id == "cp-remote-1"
        assert run.snapshot.metrics is not None
        assert run.snapshot.metrics.total_tokens == 60
        assert titled == [str(run.snapshot.id)]

        # Fork copies source state to the new remote thread.
        forked_cp = await runtime.fork_thread("src-t", "dst-t", up_to_checkpoint_id="cp-remote-1")
        assert forked_cp == "cp-remote-1"
        assert captured["seeded"][0] == {"configurable": {"thread_id": "dst-t"}}

    asyncio.run(verify())


def test_catalog_endpoint_merges_remote_and_enforces_depth_limit(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_STATE_PATH", str(tmp_path / "state.sqlite3"))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-shared-key")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    shared_hash = compute_config_hash(
        provider_type="openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-shared-key",
        static_models=["gpt-4.1-mini"],
        discovery_enabled=True,
    )

    class FakeRemote:
        mode = "remote"

        async def remote_catalog(self, *, depth=0, settings=None):
            assert depth == 0
            assert settings == {}
            return {
                "providers": [
                    {
                        "id": "openai",
                        "type": "openai",
                        "name": "OpenAI API",
                        "base_url": "https://api.openai.com/v1",
                        "config_hash": shared_hash,
                        "enabled": True,
                        "has_key": True,
                        "models": [{"id": "gpt-5-mini", "label": "gpt-5-mini", "sources": ["discovered"], "runtimes": ["remote"]}],
                        "runtimes": ["remote"],
                        "truncated": True,
                    }
                ],
                "depth": 1,
                "max_depth": MAX_DISCOVERY_DEPTH,
                "truncated": True,
            }

    prev_runtime = getattr(app.state, "runtime", None)
    app.state.runtime = FakeRemote()
    try:
        async def verify():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                # Incoming depth > MAX_DISCOVERY_DEPTH stops immediately.
                deep = (await api.get("/providers/catalog", headers={DISCOVERY_DEPTH_HEADER: "2"})).json()
                assert deep["providers"] == []
                assert deep["truncated"] is True

                # Depth 0 unions local + remote entries matching config_hash.
                res = (await api.get("/providers/catalog")).raise_for_status().json()
                assert res["max_depth"] == 1
                assert res["truncated"] is True
                by_id = {p["id"]: p for p in res["providers"]}
                assert "openai" in by_id
                assert by_id["openai"]["runtimes"] == ["local", "remote"]
                assert "api_key" not in by_id["openai"]
                assert {m["id"] for m in by_id["openai"]["models"]} >= {"gpt-4.1-mini", "gpt-5-mini"}

        asyncio.run(verify())
    finally:
        app.state.runtime = prev_runtime
