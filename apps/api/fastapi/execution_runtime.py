"""Unified ExecutionRuntime protocol and shared stream helpers for Local and RemoteGraph modes."""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

from langchain_core.messages import AIMessageChunk

from agent_workbench_core import (
    MAX_DISCOVERY_DEPTH,
    SURFACES_KEY,
    ProviderSettings,
    answering_model,
    extract_message_text,
    extract_reasoning_text,
    messages_of_last_turn,
    normalize_role,
    summarize_message_usage,
    tool_result_text,
)
from agent_workbench_core.workflow_execution import BUILTIN_TASK_HANDLERS, WORKFLOW_RECURSION_LIMIT

from apps.api.fastapi.run_state import RunMetrics, todo_dag_changes

if TYPE_CHECKING:
    from apps.api.fastapi.main import Run

ExecutionMode = Literal["local", "remote"]


def normalize_execution_mode(raw: str | None) -> ExecutionMode:
    value = (raw or "local").strip().lower()
    if value in {"local", "direct"}:
        return "local"
    if value in {"remote", "aegra"}:
        return "remote"
    raise ValueError("AGENT_EXECUTION_MODE must be local, remote, direct, or aegra.")


@dataclass
class StreamTracker:
    started: float
    first_token_at: float | None = None
    reasoning_started: float | None = None


def extract_tool_updates(data: object) -> tuple[list[str], list[str]]:
    """Extract (tool_names, tool_results) from local or serialized remote `updates` payloads."""
    if not isinstance(data, dict):
        return [], []
    names: list[str] = []
    results: list[str] = []
    for update in data.values():
        if not isinstance(update, dict):
            continue
        messages = update.get("messages")
        if not isinstance(messages, list):
            continue
        for message in messages:
            if isinstance(message, dict):
                role = normalize_role(message.get("type") or message.get("role"))
                name = message.get("name")
                content = message.get("content", "")
            else:
                role = normalize_role(getattr(message, "type", None) or getattr(message, "role", None))
                name = getattr(message, "name", None)
                content = getattr(message, "content", "")
            if role == "tool" and name:
                names.append(str(name))
                results.append(tool_result_text(content))
    return names, results


async def apply_chat_message_delta(
    run: "Run", message: object, tracker: StreamTracker
) -> None:
    """Apply incremental reasoning and text deltas identically for local and remote streams."""
    is_chunk = isinstance(message, AIMessageChunk) or (
        isinstance(message, dict) and message.get("type") in {"ai", "AIMessageChunk", "assistant"}
    )
    if not is_chunk:
        return
    r_delta = extract_reasoning_text(message)
    t_delta = extract_message_text(message)
    if r_delta:
        if tracker.reasoning_started is None:
            tracker.reasoning_started = time.perf_counter()
        await run.update(
            reasoning=run.snapshot.reasoning + r_delta,
            reasoning_active=True,
            reasoning_duration_ms=round((time.perf_counter() - tracker.reasoning_started) * 1000, 1),
        )
    if t_delta:
        if tracker.first_token_at is None:
            tracker.first_token_at = time.perf_counter()
        extra: dict[str, object] = {}
        if run.snapshot.reasoning_active:
            extra["reasoning_active"] = False
            if tracker.reasoning_started is not None:
                extra["reasoning_duration_ms"] = round(
                    (time.perf_counter() - tracker.reasoning_started) * 1000, 1
                )
        await run.update(output=run.snapshot.output + t_delta, **extra)


async def apply_chat_updates(run: "Run", data: object) -> None:
    """Apply DAG to-do updates and tool executions from local or remote `updates` payloads."""
    if todo_changes := todo_dag_changes(data, run.snapshot):
        await run.update(**todo_changes)
    names, results = extract_tool_updates(data)
    if names:
        await run.update(
            tools=[*run.snapshot.tools, *names],
            tool_results=[*run.snapshot.tool_results, *results],
        )


def build_run_metrics(
    run: "Run",
    tracker: StreamTracker,
    *,
    span_usage: dict[str, int] | None = None,
    messages: list[object] | None = None,
    tool_calls: int | None = None,
) -> RunMetrics:
    latency_ms = round((time.perf_counter() - tracker.started) * 1000, 1)
    ttft_ms = (
        round((tracker.first_token_at - tracker.started) * 1000, 1)
        if tracker.first_token_at is not None
        else None
    )
    # A thread keeps every turn, so count only the messages after the last prompt.
    messages = messages_of_last_turn(messages or [])
    usage = span_usage or {}
    if (not usage.get("total_tokens") and not usage.get("calls")) and messages:
        usage = summarize_message_usage(messages)
    out_tokens = int(usage.get("output_tokens") or 0)
    gen_ms = max(latency_ms - (ttft_ms or 0.0), 1.0)
    tps = round(out_tokens / (gen_ms / 1000.0), 1) if out_tokens > 0 else None
    return RunMetrics(
        latency_ms=latency_ms,
        ttft_ms=ttft_ms,
        tps=tps,
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=out_tokens,
        total_tokens=int(usage.get("total_tokens") or 0),
        calls=int(usage.get("calls") or 0),
        tool_calls=len(run.snapshot.tools) if tool_calls is None else tool_calls,
        effort=run.snapshot.effort,
        model=answering_model(messages),
    )


class ExecutionRuntime(Protocol):
    mode: ExecutionMode

    async def get_thread_state(self, thread_id: str) -> tuple[str | None, dict[str, Any] | None]: ...

    async def update_thread_state(self, thread_id: str, values: dict[str, Any]) -> None: ...

    async def fork_thread(
        self,
        source_thread_id: str,
        target_thread_id: str,
        *,
        up_to_checkpoint_id: str | None = None,
    ) -> str | None: ...

    async def health(self) -> dict[str, object]: ...

    async def remote_catalog(
        self, *, depth: int = 0, settings: dict[str, ProviderSettings] | None = None
    ) -> dict[str, object]: ...


class LocalRuntime:
    """In-process LangChain / LangGraph runtime executed directly inside FastAPI."""

    mode: ExecutionMode = "local"

    def __init__(self, *, get_chat_graph, get_pipeline_graph, get_checkpointer):
        self._get_chat_graph = get_chat_graph
        self._get_pipeline_graph = get_pipeline_graph
        self._get_checkpointer = get_checkpointer

    async def execute(
        self,
        run: "Run",
        payload: Any,
        *,
        tool_spans: Any = None,
        plan_executor: Any = None,
        build_executor: Any = None,
        collect_metrics: Any = None,
        latest_checkpoint_id: Any = None,
        schedule_auto_title: Any = None,
    ) -> None:
        tracker = StreamTracker(started=time.perf_counter())
        state = run.snapshot
        if state.workflow_execution is not None:
            results: dict[str, Any] = {}
            handlers = BUILTIN_TASK_HANDLERS
            if any(step.handler == "llm_review" for step in state.workflow_execution.steps.values()):
                from agent_workbench_core.workflow_execution import review_handler

                handlers = {**BUILTIN_TASK_HANDLERS, "llm_review": review_handler(run.model)}
            if tool_spans:
                handlers = {key: tool_spans.wrap_handler(key, fn) for key, fn in handlers.items()}
            executor = (
                plan_executor
                if handlers is BUILTIN_TASK_HANDLERS
                else build_executor(handlers).compile()
            )
            async for mode, data in executor.astream(
                payload,
                config={
                    "recursion_limit": WORKFLOW_RECURSION_LIMIT,
                    "callbacks": [tool_spans] if tool_spans else [],
                },
                stream_mode=["updates", "custom"],
            ):
                if mode == "custom":
                    await run.plan_event(data)
                elif "execute_task" in data:
                    results.update(data["execute_task"].get("results", {}))
            await run.finish_plan(results, metrics=collect_metrics(run, tracker))
            return

        graph = self._get_pipeline_graph() if state.kind == "pipeline" else run.agent()
        modes = ["updates", "custom"] if state.kind == "pipeline" else ["messages", "updates"]
        config: dict[str, Any] = {"configurable": {"thread_id": str(state.thread_id)}}
        if state.surfaces:
            config["configurable"][SURFACES_KEY] = True
        if tool_spans:
            config["callbacks"] = [tool_spans]
        approval = None
        async for mode, data in graph.astream(payload, config, stream_mode=modes):
            if mode == "messages":
                message, _ = data
                await apply_chat_message_delta(run, message, tracker)
                continue
            if state.kind == "pipeline":
                await run.workflow_event(mode, data)
                if mode == "updates" and "__interrupt__" in data:
                    approval = data["__interrupt__"][0].value
            elif state.kind == "chat":
                await apply_chat_updates(run, data)

        if approval is not None:
            await run.describe("Draft prepared and checked. Waiting for your approval.", approval)
            await run.update(status="waiting", approval=approval, step="review")
        elif run.snapshot.status == "running":
            if state.kind == "pipeline":
                values = (await graph.aget_state(config)).values
                accepted = values["approved"]
                if accepted:
                    await run.describe("The approved draft is ready.", values["result"])
                await run.update(
                    output=values["result"],
                    step="review",
                    status="completed" if accepted else "rejected",
                    metrics=collect_metrics(run, tracker),
                    checkpoint_id=await latest_checkpoint_id(state.thread_id),
                )
                if schedule_auto_title:
                    schedule_auto_title(run)
            else:
                values = (await graph.aget_state(config)).values
                await run.complete_chat(
                    values["messages"],
                    metrics=collect_metrics(run, tracker, messages=values.get("messages")),
                    checkpoint_id=await latest_checkpoint_id(state.thread_id),
                )
                if schedule_auto_title:
                    schedule_auto_title(run)

    async def get_thread_state(self, thread_id: str) -> tuple[str | None, dict[str, Any] | None]:
        cp = self._get_checkpointer()
        if cp is None:
            return None, None
        cp_tuple = await asyncio.to_thread(
            cp.get_tuple, {"configurable": {"thread_id": str(thread_id)}}
        )
        if cp_tuple is None:
            return None, None
        cp_id = cp_tuple.config.get("configurable", {}).get("checkpoint_id")
        values = cp_tuple.checkpoint.get("channel_values")
        return cp_id, values if isinstance(values, dict) else None

    async def update_thread_state(self, thread_id: str, values: dict[str, Any]) -> None:
        graph = self._get_chat_graph()
        await graph.aupdate_state({"configurable": {"thread_id": str(thread_id)}}, values)

    async def fork_thread(
        self,
        source_thread_id: str,
        target_thread_id: str,
        *,
        up_to_checkpoint_id: str | None = None,
    ) -> str | None:
        cp = self._get_checkpointer()
        if cp is None or not hasattr(cp, "fork_thread"):
            return None
        return await asyncio.to_thread(
            cp.fork_thread,
            source_thread_id,
            target_thread_id,
            up_to_checkpoint_id=up_to_checkpoint_id,
        )

    async def health(self) -> dict[str, object]:
        return {"mode": "local", "connected": True}

    async def remote_catalog(
        self, *, depth: int = 0, settings: dict[str, ProviderSettings] | None = None
    ) -> dict[str, object]:
        return {
            "providers": [],
            "depth": depth,
            "max_depth": MAX_DISCOVERY_DEPTH,
            "truncated": False,
        }


def default_remote_mode_flags() -> dict[str, object]:
    raw = os.getenv("AGENT_EXECUTION_MODE", "local")
    mode = normalize_execution_mode(raw)
    return {
        "execution_mode": mode,
        "remote_url_configured": bool(os.getenv("AEGRA_URL", "").strip()),
        "recovery_enabled": os.getenv("AGENT_AEGRA_RECOVERY") == "1",
    }
