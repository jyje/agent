"""Durable product run state, observations, feedback, and session indexes for FastAPI."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, JsonValue

from agent_workbench_core import ProviderSettings
from agent_workbench_core.checkpoints import SqliteCheckpointSaver, open_private_sqlite
from agent_workbench_core.events import (
    extract_reasoning_text,
    json_safe as _json_safe,
    normalize_role as _normalize_role,
    normalize_tool_call as _normalize_tool_call,
    tool_result_text,
)
from agent_workbench_core.workflow_execution import WorkflowExecution
from agent_workbench_core.workflow_plan import (
    TaskProgress,
    WorkflowDependency,
    WorkflowPlan,
    WorkflowPlanUpdate,
    WorkflowTask,
    reconcile_task_progress,
)

Kind = Literal["chat", "pipeline"]
Status = Literal["running", "waiting", "completed", "rejected", "cancelled", "failed"]
RatingSync = Literal["local", "sent", "retry"]
TERMINAL = {"completed", "rejected", "cancelled", "failed"}


class WorkflowLog(BaseModel):
    node_id: str
    revision: int
    message: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WorkbenchTodo(TaskProgress):
    pass


def updated_todos(data) -> list[WorkbenchTodo] | None:
    if not isinstance(data, dict):
        return None
    for value in data.values():
        for update in value if isinstance(value, list) else [value]:
            if isinstance(update, dict) and "todos" in update:
                return [WorkbenchTodo.model_validate(todo) for todo in update["todos"]]
    return None


def todo_dag_changes(data, current: "Snapshot") -> dict | None:
    """Extract DAG todo updates (stable IDs + dependencies) or fall back to flat todos."""
    dag_entries = None
    if isinstance(data, dict):
        if isinstance(data.get("todo_dag"), list):
            dag_entries = data["todo_dag"]
        else:
            for value in data.values():
                for update in value if isinstance(value, list) else [value]:
                    if isinstance(update, dict) and isinstance(update.get("todo_dag"), list):
                        dag_entries = update["todo_dag"]
                        break
                if dag_entries is not None:
                    break
    if dag_entries is not None:
        todos = [
            WorkbenchTodo(content=entry["content"], status=entry["status"])
            for entry in dag_entries
        ]
        tasks = [
            WorkflowTask(
                task_id=UUID(str(entry["task_id"])),
                content=entry["content"],
                status=entry["status"],
            )
            for entry in dag_entries
        ]
        id_map = {entry["id"]: UUID(str(entry["task_id"])) for entry in dag_entries if entry.get("id")}
        deps = tuple(
            WorkflowDependency(
                from_task_id=id_map[dep],
                to_task_id=UUID(str(entry["task_id"])),
            )
            for entry in dag_entries
            for dep in entry.get("depends_on", [])
            if dep in id_map
        )
        base_plan = current.workflow_plan or WorkflowPlan()
        plan = base_plan.revise(
            tasks,
            WorkflowPlanUpdate(
                expected_plan_revision=base_plan.plan_revision,
                dependencies=deps,
            ),
        )
        if (
            todos != current.todos
            or tasks != current.workflow_tasks
            or plan != current.workflow_plan
        ):
            return {"todos": todos, "workflow_tasks": tasks, "workflow_plan": plan}
        return None

    todos = updated_todos(data)
    if todos is not None and todos != current.todos:
        return {"todos": todos}
    return None


class RunMetrics(BaseModel):
    latency_ms: float | None = None
    ttft_ms: float | None = None
    tps: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    calls: int = 0
    tool_calls: int = 0
    effort: str | None = None
    # The model that answered. `model_label` is the one that the user picked, if any.
    model: str | None = None


class Snapshot(BaseModel):
    id: UUID
    thread_id: UUID
    kind: Kind
    prompt: str
    status: Status = "running"
    output: str = ""
    reasoning: str = ""
    reasoning_active: bool = False
    reasoning_duration_ms: float | None = None
    trace_id: str | None = None
    provider: str | None = None
    model_label: str | None = None
    model_activity: str | None = None
    workflow_brief: str = ""
    approval: str | None = None
    step: str | None = None
    tools: list[str] = Field(default_factory=list)
    tool_results: list[str] = Field(default_factory=list)
    todos: list[WorkbenchTodo] | None = None
    workflow_tasks: list[WorkflowTask] | None = None
    workflow_plan: WorkflowPlan | None = None
    workflow_execution: WorkflowExecution | None = None
    workflow_results: dict[str, JsonValue] = Field(default_factory=dict)
    error: str | None = None
    revision: int = 0
    workflow_logs: list[WorkflowLog] = Field(default_factory=list)
    workflow_draft: str | None = None
    workflow_nodes: dict[str, str] = Field(default_factory=dict)
    workflow_artifacts: dict[str, str] = Field(default_factory=dict)
    effort: str | None = None
    surfaces: bool = False
    metrics: RunMetrics | None = None
    checkpoint_id: str | None = None

    def node_changes(self, node: str, state: str, *, artifact: str | None = None) -> dict:
        changes = {"workflow_nodes": {**self.workflow_nodes, node: state}}
        if self.workflow_nodes.get(node) != state:
            changes["workflow_logs"] = [
                *self.workflow_logs,
                WorkflowLog(
                    node_id=node,
                    revision=self.revision + 1,
                    message={
                        "running": "Task started.",
                        "done": "Task completed.",
                        "skipped": "Branch skipped.",
                    }[state],
                ),
            ]
        if artifact is not None:
            changes["workflow_artifacts"] = {**self.workflow_artifacts, "draft.txt": artifact}
        return changes

    def initialize_plan(
        self,
        previous: Snapshot | None,
        update: WorkflowPlanUpdate | None,
    ) -> None:
        prior_tasks = (previous.workflow_tasks or []) if previous else []
        plan = (previous.workflow_plan if previous else None) or WorkflowPlan()
        if self.workflow_tasks is not None:
            tasks = self.workflow_tasks
            self.todos = [WorkbenchTodo(content=task.content, status=task.status) for task in tasks]
        else:
            if self.todos is None and previous:
                self.todos = previous.todos
                tasks = (
                    prior_tasks
                    if previous.workflow_tasks is not None
                    else reconcile_task_progress([], self.todos or [])
                )
            else:
                tasks = (
                    reconcile_task_progress(prior_tasks, self.todos)
                    if self.todos is not None
                    else prior_tasks
                )
        if self.todos is not None or update is not None or (previous and previous.workflow_plan):
            self.workflow_tasks = tasks
            self.workflow_plan = plan.revise(tasks, update)

    @property
    def can_continue_chat(self) -> bool:
        return self.kind == "chat" and (
            self.status == "completed"
            or (self.status in TERMINAL and self.workflow_execution is not None)
        )

    def advance(self, **changes) -> Snapshot:
        if (
            self.kind == "chat"
            and self.workflow_execution is None
            and changes.get("todos") is not None
            and "workflow_tasks" not in changes
            and "workflow_plan" not in changes
        ):
            tasks = reconcile_task_progress(self.workflow_tasks or [], changes["todos"])
            changes.update(
                workflow_tasks=tasks,
                workflow_plan=(self.workflow_plan or WorkflowPlan()).revise(tasks),
            )
        if changes.get("status") in TERMINAL:
            changes["model_activity"] = None
        next_snapshot = self.model_copy(update={**changes, "revision": self.revision + 1})
        if self.kind != "pipeline" or self.workflow_execution is not None:
            return next_snapshot
        if next_snapshot.approval is not None:
            next_snapshot.workflow_draft = next_snapshot.approval

        messages: list[tuple[Literal["draft", "review", "result"], str]] = []
        if self.step != next_snapshot.step and next_snapshot.step == "draft":
            messages.append(("draft", "Draft prepared."))
        if self.status != next_snapshot.status:
            match next_snapshot.status:
                case "waiting":
                    messages.append(("review", "Waiting for a human decision."))
                case "running" if self.status == "waiting":
                    if next_snapshot.workflow_draft is None:
                        next_snapshot.workflow_draft = self.approval
                    messages.append(("review", "Decision submitted."))
                case "completed":
                    messages.extend([("review", "Draft approved."), ("result", "Result returned.")])
                case "rejected":
                    messages.append(("review", "Draft rejected."))
                case "failed" | "cancelled":
                    node = "review" if next_snapshot.step == "review" else "draft"
                    fallback = (
                        "Workflow failed."
                        if next_snapshot.status == "failed"
                        else "Workflow cancelled."
                    )
                    messages.append((node, next_snapshot.error or fallback))
        next_snapshot.workflow_logs = [
            *next_snapshot.workflow_logs,
            *(
                WorkflowLog(node_id=node, revision=next_snapshot.revision, message=message)
                for node, message in messages
            ),
        ]
        return next_snapshot


class UsageSummary(BaseModel):
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    characters: int = 0


class RatingState(BaseModel):
    value: Literal[0, 1]
    sync: RatingSync


class SessionSummary(BaseModel):
    id: UUID
    title: str
    kind: Kind
    status: Status
    runs: list[UUID]
    pinned: bool = False
    forked_from: UUID | None = None


class WorkspaceStats(BaseModel):
    runs: int = 0
    waiting: int = 0
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    helpful: int = 0
    unhelpful: int = 0


class SessionList(BaseModel):
    sessions: list[SessionSummary] = Field(default_factory=list)
    ratings: dict[str, RatingState] = Field(default_factory=dict)
    stats: WorkspaceStats = Field(default_factory=WorkspaceStats)
    user: str | None = None


class SessionMessage(BaseModel):
    id: str | None = None
    role: str
    content: JsonValue = ""
    reasoning: str | None = None
    name: str | None = None
    tool_calls: list[dict[str, JsonValue]] | None = None
    tool_call_id: str | None = None


class SessionToolExecution(BaseModel):
    id: str | None = None
    name: str
    arguments: JsonValue = None
    output: JsonValue = None


class SessionState(BaseModel):
    checkpoint_id: str | None = None
    messages: list[SessionMessage] = Field(default_factory=list)
    tools: list[SessionToolExecution] = Field(default_factory=list)
    todos: list[WorkbenchTodo] = Field(default_factory=list)


class SessionDetail(BaseModel):
    session: SessionSummary
    runs: list[Snapshot] = Field(default_factory=list)
    state: SessionState = Field(default_factory=SessionState)


class SpanInference(BaseModel):
    provider: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    characters: int | None = None
    tools: list[str] = Field(default_factory=list)


class SpanRecord(BaseModel):
    id: str
    name: str
    parent: str | None = None
    duration_ms: float
    failed: bool
    inference: SpanInference | None = None


class TraceRow(BaseModel):
    """One run, shown as a trace row in the Observability data grid."""

    id: UUID
    session: UUID
    kind: Kind
    name: str
    status: Status
    model: str | None = None
    provider: str | None = None
    started_at: float | None = None
    latency_ms: float | None = None
    ttft_ms: float | None = None
    tps: float | None = None
    spans: int = 0
    errors: int = 0
    usage: UsageSummary = Field(default_factory=UsageSummary)
    rating: Literal[0, 1] | None = None


class SessionRow(BaseModel):
    id: UUID
    title: str
    kind: Kind
    status: Status
    traces: int = 0
    started_at: float | None = None
    updated_at: float | None = None
    latency_ms: float = 0
    errors: int = 0
    usage: UsageSummary = Field(default_factory=UsageSummary)
    models: list[str] = Field(default_factory=list)


class SpanRow(BaseModel):
    id: str
    trace: UUID
    session: UUID
    name: str
    parent: str | None = None
    type: Literal["generation", "tool", "span"]
    started_at: float | None = None
    duration_ms: float
    failed: bool
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class ObservabilityOverview(BaseModel):
    sessions: list[SessionRow] = Field(default_factory=list)
    traces: list[TraceRow] = Field(default_factory=list)
    spans: list[SpanRow] = Field(default_factory=list)


def _span_type(name: str, payload: dict) -> Literal["generation", "tool", "span"]:
    if payload.get("inference"):
        return "generation"
    return "tool" if name.startswith(("tool.", "task.")) else "span"


def run_usage(snapshot: Snapshot, spans: list[dict]) -> UsageSummary:
    """Token usage of one run, from its model spans or else from its metrics."""
    usage = UsageSummary()
    for span in spans:
        if inference := span.get("inference"):
            usage.calls += 1
            usage.input_tokens += int(inference.get("input_tokens") or 0)
            usage.output_tokens += int(inference.get("output_tokens") or 0)
            usage.characters += int(inference.get("characters") or 0)
    if not usage.calls and (metrics := snapshot.metrics):
        # A remote server runs the model, so its calls leave no spans here.
        usage.calls = metrics.calls
        usage.input_tokens = metrics.input_tokens
        usage.output_tokens = metrics.output_tokens
    usage.total_tokens = usage.input_tokens + usage.output_tokens
    return usage


OverviewRows = tuple[list[tuple["Snapshot", int | None]], list[tuple[str | None, int, dict]]]


def build_overview(
    run_rows: list[tuple[Snapshot, int | None]],
    span_rows: list[tuple[str | None, int, dict]],
    span_limit: int = 2000,
) -> ObservabilityOverview:
    """Aggregate stored runs and spans into Langfuse-style sessions, traces and spans."""
    by_run: dict[str, list[tuple[int, dict]]] = {}
    for run_id, start_ns, payload in span_rows:
        if run_id:
            by_run.setdefault(run_id, []).append((int(start_ns), payload))

    traces: list[TraceRow] = []
    spans: list[SpanRow] = []
    for snapshot, rating in run_rows:
        rows = sorted(by_run.get(str(snapshot.id), []), key=lambda item: item[0])
        usage = run_usage(snapshot, [payload for _, payload in rows])
        start = rows[0][0] if rows else None
        end = max((t + payload.get("duration_ms", 0) * 1e6 for t, payload in rows), default=None)
        provider = next(
            (p["inference"].get("provider") for _, p in rows if p.get("inference")), None
        ) or snapshot.provider
        traces.append(
            TraceRow(
                id=snapshot.id,
                session=snapshot.thread_id,
                kind=snapshot.kind,
                name=snapshot.prompt[:120],
                status=snapshot.status,
                model=snapshot.model_label or (snapshot.metrics.model if snapshot.metrics else None),
                provider=provider,
                started_at=start / 1e9 if start is not None else None,
                latency_ms=(
                    snapshot.metrics.latency_ms
                    if snapshot.metrics and snapshot.metrics.latency_ms is not None
                    else (round((end - start) / 1e6, 2) if start is not None and end else None)
                ),
                ttft_ms=snapshot.metrics.ttft_ms if snapshot.metrics else None,
                tps=snapshot.metrics.tps if snapshot.metrics else None,
                spans=len(rows),
                errors=sum(1 for _, p in rows if p.get("failed")) + (snapshot.status == "failed"),
                usage=usage,
                rating=rating if rating in (0, 1) else None,
            )
        )
        for t, payload in rows:
            inference = payload.get("inference") or {}
            spans.append(
                SpanRow(
                    id=payload["id"],
                    trace=snapshot.id,
                    session=snapshot.thread_id,
                    name=payload.get("name", ""),
                    parent=payload.get("parent"),
                    type=_span_type(payload.get("name", ""), payload),
                    started_at=t / 1e9,
                    duration_ms=payload.get("duration_ms", 0),
                    failed=bool(payload.get("failed")),
                    model=inference.get("model"),
                    input_tokens=inference.get("input_tokens"),
                    output_tokens=inference.get("output_tokens"),
                )
            )

    sessions: dict[UUID, SessionRow] = {}
    for row in traces:
        entry = sessions.get(row.session)
        if entry is None:
            entry = sessions[row.session] = SessionRow(
                id=row.session, title=row.name[:64], kind=row.kind, status=row.status
            )
        entry.traces += 1
        entry.status = row.status
        entry.errors += row.errors
        entry.latency_ms = round(entry.latency_ms + (row.latency_ms or 0), 2)
        if row.started_at is not None:
            entry.started_at = min(entry.started_at or row.started_at, row.started_at)
            end = row.started_at + (row.latency_ms or 0) / 1000
            entry.updated_at = max(entry.updated_at or end, end)
        for key in ("calls", "input_tokens", "output_tokens", "total_tokens", "characters"):
            setattr(entry.usage, key, getattr(entry.usage, key) + getattr(row.usage, key))
        if row.model and row.model not in entry.models:
            entry.models.append(row.model)

    newest = lambda item: item.started_at or 0  # noqa: E731
    spans.sort(key=newest, reverse=True)
    return ObservabilityOverview(
        sessions=sorted(sessions.values(), key=lambda item: item.updated_at or 0, reverse=True),
        traces=sorted(traces, key=newest, reverse=True),
        spans=spans[:span_limit],
    )


class ObservabilityReport(BaseModel):
    session: UUID
    trace: str | None
    spans: list[SpanRecord]
    usage: UsageSummary = Field(default_factory=UsageSummary)
    rating: RatingState | None = None


@dataclass
class StoredRun:
    snapshot: Snapshot
    remote_run_id: str | None = None
    trace_headers: dict[str, str] = field(default_factory=dict)
    operation_id: UUID | None = None
    approved: bool | None = None
    owner: str = "default"
    rating: int | None = None
    rating_sync: str | None = None


class RunConflict(Exception):
    pass


class ThreadNotFound(Exception):
    pass


class ModelMismatch(Exception):
    pass


def default_state_path() -> str | Path | None:
    configured = os.environ.get("AGENT_STATE_PATH")
    if configured is not None:
        value = configured.strip()
        if value.lower() in {"", "none", "off", "0"}:
            return None
        if value == ":memory:":
            return ":memory:"
        return Path(value).expanduser()

    from apps.api.fastapi.device_store import agent_data_dir

    return agent_data_dir() / "state.sqlite3"


def _serialize_message(raw: object) -> SessionMessage:
    reasoning = extract_reasoning_text(raw) or None
    if isinstance(raw, dict):
        role = _normalize_role(raw.get("role") or raw.get("type") or "unknown")
        raw_calls = raw.get("tool_calls")
        tool_calls = (
            [_normalize_tool_call(call) for call in raw_calls if isinstance(call, dict)]
            if isinstance(raw_calls, list) and raw_calls
            else None
        )
        return SessionMessage(
            id=str(raw["id"]) if raw.get("id") is not None else None,
            role=role,
            content=_json_safe(raw.get("content", "")),
            reasoning=reasoning,
            name=str(raw["name"]) if raw.get("name") is not None else None,
            tool_calls=tool_calls,
            tool_call_id=str(raw["tool_call_id"]) if raw.get("tool_call_id") is not None else None,
        )
    role = _normalize_role(getattr(raw, "type", None) or getattr(raw, "role", None) or "unknown")
    raw_id = getattr(raw, "id", None)
    raw_name = getattr(raw, "name", None)
    raw_calls = getattr(raw, "tool_calls", None)
    raw_call_id = getattr(raw, "tool_call_id", None)
    tool_calls = (
        [_normalize_tool_call(call) for call in raw_calls if isinstance(call, dict)]
        if isinstance(raw_calls, list) and raw_calls
        else None
    )
    return SessionMessage(
        id=str(raw_id) if raw_id is not None else None,
        role=role,
        content=_json_safe(getattr(raw, "content", "")),
        reasoning=reasoning,
        name=str(raw_name) if raw_name is not None else None,
        tool_calls=tool_calls,
        tool_call_id=str(raw_call_id) if raw_call_id is not None else None,
    )


def _extract_tool_executions(
    messages: list[SessionMessage], snapshots: list[Snapshot]
) -> list[SessionToolExecution]:
    executions: list[SessionToolExecution] = []
    by_call_id: dict[str, SessionToolExecution] = {}
    for msg in messages:
        if msg.role == "assistant" and msg.tool_calls:
            for call in msg.tool_calls:
                fn = call.get("function") if isinstance(call.get("function"), dict) else {}
                name = str(fn.get("name") or "")
                raw_args = fn.get("arguments")
                parsed_args: JsonValue = raw_args
                if isinstance(raw_args, str):
                    try:
                        parsed_args = json.loads(raw_args)
                    except ValueError:
                        parsed_args = raw_args
                call_id = str(call["id"]) if call.get("id") is not None else None
                item = SessionToolExecution(id=call_id, name=name, arguments=parsed_args)
                executions.append(item)
                if call_id:
                    by_call_id[call_id] = item
        elif msg.role == "tool":
            if msg.tool_call_id and msg.tool_call_id in by_call_id:
                by_call_id[msg.tool_call_id].output = msg.content
            else:
                executions.append(
                    SessionToolExecution(
                        id=msg.tool_call_id,
                        name=msg.name or "tool",
                        output=msg.content,
                    )
                )
    if executions:
        return executions
    for snap in snapshots:
        for idx, tool_name in enumerate(snap.tools):
            out = snap.tool_results[idx] if idx < len(snap.tool_results) else None
            executions.append(
                SessionToolExecution(id=f"{snap.id}:tool:{idx}", name=tool_name, output=out)
            )
    return executions


def _build_session_detail(
    thread_id: UUID,
    snapshots: list[Snapshot],
    meta: tuple[str | None, bool, str | None] | None = None,
    *,
    checkpoint_id: str | None = None,
    channel_values: dict | None = None,
) -> SessionDetail | None:
    if not snapshots:
        return None
    title_override, pinned, forked_from = meta or (None, False, None)
    first = snapshots[0]
    latest = snapshots[-1]
    summary = SessionSummary(
        id=thread_id,
        title=(title_override or first.prompt[:64]).strip() or first.prompt[:64],
        kind=latest.kind,
        status=latest.status,
        runs=[snap.id for snap in snapshots],
        pinned=pinned,
        forked_from=UUID(forked_from) if forked_from else None,
    )

    messages: list[SessionMessage] = []
    todos: list[WorkbenchTodo] = []
    if isinstance(channel_values, dict):
        raw_messages = channel_values.get("messages")
        if isinstance(raw_messages, list):
            messages = [_serialize_message(msg) for msg in raw_messages]
        raw_todos = channel_values.get("todos")
        if isinstance(raw_todos, list):
            todos = [WorkbenchTodo.model_validate(item) for item in raw_todos if isinstance(item, dict)]

    if not messages:
        for snap in snapshots:
            messages.append(SessionMessage(id=f"{snap.id}:prompt", role="user", content=snap.prompt))
            if snap.tools:
                tool_calls = [
                    {
                        "id": f"{snap.id}:tool:{idx}",
                        "type": "function",
                        "function": {"name": name, "arguments": "{}"},
                    }
                    for idx, name in enumerate(snap.tools)
                ]
                messages.append(
                    SessionMessage(
                        id=f"{snap.id}:tool_calls",
                        role="assistant",
                        content="",
                        tool_calls=tool_calls,
                    )
                )
                for idx, name in enumerate(snap.tools):
                    result = snap.tool_results[idx] if idx < len(snap.tool_results) else ""
                    messages.append(
                        SessionMessage(
                            id=f"{snap.id}:tool_result:{idx}",
                            role="tool",
                            name=name,
                            tool_call_id=f"{snap.id}:tool:{idx}",
                            content=result,
                        )
                    )
            if snap.output is not None:
                messages.append(
                    SessionMessage(
                        id=f"{snap.id}:output",
                        role="assistant",
                        content=snap.output,
                        reasoning=snap.reasoning or None,
                    )
                )

    if not todos:
        for snap in reversed(snapshots):
            if snap.todos:
                todos = list(snap.todos)
                break

    tools = _extract_tool_executions(messages, snapshots)
    resolved_checkpoint = checkpoint_id or next(
        (snap.checkpoint_id for snap in reversed(snapshots) if snap.checkpoint_id),
        None,
    )
    return SessionDetail(
        session=summary,
        runs=snapshots,
        state=SessionState(
            checkpoint_id=resolved_checkpoint,
            messages=messages,
            tools=tools,
            todos=todos,
        ),
    )


def _aggregate_sessions(
    run_rows: list[tuple[str, str, Snapshot, int | None, str | None]],
    spans: list[tuple[str | None, dict]],
    user: str | None,
    meta: dict[str, tuple[str | None, bool, str | None]] | None = None,
) -> SessionList:
    threads: dict[UUID, dict] = {}
    ratings: dict[str, RatingState] = {}
    meta_map = meta or {}
    waiting = 0
    helpful = 0
    unhelpful = 0

    for position, (_, _, snapshot, rating, rating_sync) in enumerate(run_rows):
        if snapshot.status == "waiting":
            waiting += 1
        if rating in (0, 1) and rating_sync in ("local", "sent", "retry"):
            ratings[str(snapshot.id)] = RatingState(value=rating, sync=rating_sync)
            if rating == 1:
                helpful += 1
            else:
                unhelpful += 1
        entry = threads.get(snapshot.thread_id)
        if entry is None:
            custom_title, is_pinned, forked_from = meta_map.get(
                str(snapshot.thread_id), (None, False, None)
            )
            threads[snapshot.thread_id] = {
                "id": snapshot.thread_id,
                "title": custom_title or snapshot.prompt[:64],
                "kind": snapshot.kind,
                "status": snapshot.status,
                "runs": [snapshot.id],
                "pinned": bool(is_pinned),
                "forked_from": UUID(forked_from) if forked_from else None,
                "last_pos": position,
            }
        else:
            if snapshot.id not in entry["runs"]:
                entry["runs"].append(snapshot.id)
            entry["status"] = snapshot.status
            entry["last_pos"] = position

    ordered = sorted(
        threads.values(), key=lambda item: (item["pinned"], item["last_pos"]), reverse=True
    )[:100]
    sessions = [
        SessionSummary(
            id=item["id"],
            title=item["title"],
            kind=item["kind"],
            status=item["status"],
            runs=item["runs"],
            pinned=item["pinned"],
            forked_from=item["forked_from"],
        )
        for item in ordered
    ]

    spans_by_run: dict[str | None, list[dict]] = {}
    for run_id, span in spans:
        spans_by_run.setdefault(run_id, []).append(span)
    usages = [
        run_usage(snapshot, spans_by_run.get(str(snapshot.id), []))
        for _, _, snapshot, _, _ in run_rows
    ]

    return SessionList(
        sessions=sessions,
        ratings=ratings,
        stats=WorkspaceStats(
            runs=len(run_rows),
            waiting=waiting,
            calls=sum(usage.calls for usage in usages),
            input_tokens=sum(usage.input_tokens for usage in usages),
            output_tokens=sum(usage.output_tokens for usage in usages),
            total_tokens=sum(usage.total_tokens for usage in usages),
            helpful=helpful,
            unhelpful=unhelpful,
        ),
        user=user,
    )


class SqliteRuns:
    """Self-contained SQLite durable store for direct-mode runs, SSE revisions, spans, and auth."""

    recovery = False

    def __init__(self, path: str | Path = ":memory:"):
        self.path = path
        self.lock = threading.RLock()
        self.conn = open_private_sqlite(path)
        self.closed = False
        self._init_schema()
        self.checkpointer = SqliteCheckpointSaver(self.conn, lock=self.lock)

    def _init_schema(self) -> None:
        with self.lock, self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    position INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL UNIQUE,
                    thread_id TEXT NOT NULL,
                    owner TEXT NOT NULL DEFAULT 'default',
                    revision INTEGER NOT NULL,
                    snapshot TEXT NOT NULL,
                    remote_run_id TEXT,
                    trace_headers TEXT NOT NULL DEFAULT '{}',
                    operation_id TEXT,
                    approved INTEGER,
                    rating INTEGER,
                    rating_sync TEXT,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_runs_thread_pos
                    ON runs (thread_id, position DESC);
                CREATE INDEX IF NOT EXISTS idx_runs_owner_pos
                    ON runs (owner, position DESC);

                CREATE TABLE IF NOT EXISTS run_events (
                    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL,
                    snapshot TEXT NOT NULL,
                    PRIMARY KEY (run_id, revision)
                );

                CREATE TABLE IF NOT EXISTS session_meta (
                    thread_id TEXT NOT NULL,
                    owner TEXT NOT NULL DEFAULT 'default',
                    title TEXT,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    forked_from TEXT,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (thread_id, owner)
                );

                CREATE TABLE IF NOT EXISTS run_spans (
                    trace_id TEXT NOT NULL,
                    span_id TEXT NOT NULL,
                    run_id TEXT,
                    start_ns INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (trace_id, span_id)
                );
                CREATE INDEX IF NOT EXISTS idx_run_spans_run
                    ON run_spans (run_id, start_ns);

                CREATE TABLE IF NOT EXISTS user_sessions (
                    token_hash TEXT PRIMARY KEY,
                    owner TEXT NOT NULL,
                    username TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL
                );

                CREATE TABLE IF NOT EXISTS provider_settings (
                    owner TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    discovery_enabled INTEGER,
                    models TEXT,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (owner, provider_id)
                );
                """
            )
            for column in ("session_meta ADD COLUMN forked_from TEXT", "user_sessions ADD COLUMN expires_at REAL"):
                try:
                    self.conn.execute(f"ALTER TABLE {column}")
                except sqlite3.OperationalError:
                    pass

    async def setup(self, active_ids: set[UUID] | None = None) -> int:
        return await asyncio.to_thread(self.recover_interrupted, active_ids or set())

    def recover_interrupted(self, active_ids: set[UUID] | None = None) -> int:
        """Mark runs left in 'running' state by a stopped direct-mode process as failed."""
        keep = {str(run_id) for run_id in (active_ids or set())}
        recovered = 0
        now = time.time()
        with self.lock, self.conn:
            rows = self.conn.execute(
                """
                SELECT id, revision, snapshot FROM runs
                WHERE json_extract(snapshot, '$.status') = 'running'
                """
            ).fetchall()
            for run_id, revision, raw_snapshot in rows:
                if run_id in keep:
                    continue
                failed = Snapshot.model_validate_json(raw_snapshot).advance(
                    status="failed",
                    error="API restarted while the run was in progress.",
                )
                payload = failed.model_dump_json()
                updated = self.conn.execute(
                    """
                    UPDATE runs SET revision = ?, snapshot = ?, updated_at = ?
                    WHERE id = ? AND revision = ?
                    """,
                    (failed.revision, payload, now, run_id, revision),
                )
                if updated.rowcount == 1:
                    self.conn.execute(
                        "INSERT OR REPLACE INTO run_events (run_id, revision, snapshot) VALUES (?, ?, ?)",
                        (run_id, failed.revision, payload),
                    )
                    recovered += 1
        return recovered

    def close(self) -> None:
        with self.lock:
            if not self.closed:
                self.closed = True
                self.conn.close()

    def _create_sync(
        self,
        snapshot: Snapshot,
        *,
        follow_up: bool,
        plan_update: WorkflowPlanUpdate | None,
        owner: str,
        check_model: bool,
        active_ids: set[UUID],
    ) -> UUID | None:
        now = time.time()
        with self.lock, self.conn:
            previous: Snapshot | None = None
            if follow_up:
                row = self.conn.execute(
                    """
                    SELECT snapshot, owner FROM runs WHERE thread_id = ?
                    ORDER BY position DESC LIMIT 1
                    """,
                    (str(snapshot.thread_id),),
                ).fetchone()
                if row is None or row[1] != owner:
                    raise ThreadNotFound
                previous = Snapshot.model_validate_json(row[0])
                if previous.kind != "chat" or snapshot.kind != "chat":
                    raise ThreadNotFound
                if not previous.can_continue_chat or previous.id in active_ids:
                    raise RunConflict
                if check_model and (
                    previous.model_label != snapshot.model_label
                    or previous.provider != snapshot.provider
                ):
                    raise ModelMismatch
            if snapshot.kind == "chat":
                snapshot.initialize_plan(previous, plan_update)
            payload = snapshot.model_dump_json()
            cur = self.conn.execute(
                """
                INSERT INTO runs (id, thread_id, owner, revision, snapshot, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO NOTHING
                """,
                (
                    str(snapshot.id),
                    str(snapshot.thread_id),
                    owner,
                    snapshot.revision,
                    payload,
                    now,
                ),
            )
            if cur.rowcount != 1:
                raise RunConflict
            self.conn.execute(
                "INSERT INTO run_events (run_id, revision, snapshot) VALUES (?, ?, ?)",
                (str(snapshot.id), snapshot.revision, payload),
            )
        return None

    async def create(
        self,
        snapshot: Snapshot,
        *,
        follow_up: bool,
        plan_update: WorkflowPlanUpdate | None = None,
        owner: str = "default",
        check_model: bool = True,
        active_ids: set[UUID] | None = None,
    ) -> UUID | None:
        return await asyncio.to_thread(
            self._create_sync,
            snapshot,
            follow_up=follow_up,
            plan_update=plan_update,
            owner=owner,
            check_model=check_model,
            active_ids=active_ids or set(),
        )

    def _get_sync(self, run_id: UUID, owner: str | None) -> StoredRun | None:
        with self.lock:
            row = self.conn.execute(
                """
                SELECT snapshot, remote_run_id, trace_headers, operation_id, approved,
                       owner, rating, rating_sync
                FROM runs WHERE id = ?
                """,
                (str(run_id),),
            ).fetchone()
        if row is None:
            return None
        row_owner = row[5]
        if owner is not None and row_owner != owner:
            return None
        return StoredRun(
            snapshot=Snapshot.model_validate_json(row[0]),
            remote_run_id=row[1],
            trace_headers=json.loads(row[2] or "{}"),
            operation_id=UUID(row[3]) if row[3] else None,
            approved=None if row[4] is None else bool(row[4]),
            owner=row_owner,
            rating=row[6],
            rating_sync=row[7],
        )

    async def get(self, run_id: UUID, *, owner: str | None = None) -> StoredRun | None:
        return await asyncio.to_thread(self._get_sync, run_id, owner)

    def _save_sync(self, run: StoredRun) -> None:
        snapshot = run.snapshot
        payload = snapshot.model_dump_json()
        approved = None if run.approved is None else int(bool(run.approved))
        with self.lock, self.conn:
            cur = self.conn.execute(
                """
                UPDATE runs
                SET revision = ?, snapshot = ?, remote_run_id = ?, trace_headers = ?,
                    operation_id = ?, approved = ?, updated_at = ?
                WHERE id = ? AND revision = ?
                """,
                (
                    snapshot.revision,
                    payload,
                    run.remote_run_id,
                    json.dumps(run.trace_headers),
                    str(run.operation_id) if run.operation_id else None,
                    approved,
                    time.time(),
                    str(snapshot.id),
                    snapshot.revision - 1,
                ),
            )
            if cur.rowcount != 1:
                raise RunConflict
            self.conn.execute(
                "INSERT INTO run_events (run_id, revision, snapshot) VALUES (?, ?, ?)",
                (str(snapshot.id), snapshot.revision, payload),
            )

    async def save(self, run: StoredRun) -> None:
        await asyncio.to_thread(self._save_sync, run)

    def _events_after_sync(self, run_id: UUID, cursor: int) -> list[Snapshot]:
        with self.lock:
            rows = self.conn.execute(
                """
                SELECT snapshot FROM run_events
                WHERE run_id = ? AND revision > ?
                ORDER BY revision ASC LIMIT 64
                """,
                (str(run_id), cursor),
            ).fetchall()
        return [Snapshot.model_validate_json(row[0]) for row in rows]

    async def events_after(self, run_id: UUID, cursor: int) -> list[Snapshot]:
        return await asyncio.to_thread(self._events_after_sync, run_id, cursor)

    def record_span(
        self, trace_id: str, run_id: str | None, start_ns: int, row: dict
    ) -> None:
        span_id = str(row.get("id") or "")
        if not trace_id or not span_id:
            return
        with self.lock:
            if self.closed:
                return
            try:
                with self.conn:
                    self.conn.execute(
                        """
                        INSERT OR REPLACE INTO run_spans (trace_id, span_id, run_id, start_ns, payload)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (trace_id, span_id, run_id, int(start_ns), json.dumps(row)),
                    )
            except sqlite3.Error:
                pass

    def _read_spans_sync(self, trace_id: str | None, run_id: str) -> list[dict]:
        if not trace_id:
            return []
        with self.lock:
            rows = self.conn.execute(
                """
                SELECT payload FROM run_spans
                WHERE trace_id = ? AND run_id = ?
                ORDER BY start_ns ASC
                """,
                (trace_id, run_id),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    async def read_spans(self, trace_id: str | None, run_id: str) -> list[dict]:
        return await asyncio.to_thread(self._read_spans_sync, trace_id, run_id)

    def _save_feedback_sync(
        self, run_id: UUID, owner: str, value: int, sync: RatingSync
    ) -> bool:
        with self.lock, self.conn:
            cur = self.conn.execute(
                """
                UPDATE runs SET rating = ?, rating_sync = ?, updated_at = ?
                WHERE id = ? AND owner = ?
                """,
                (value, sync, time.time(), str(run_id), owner),
            )
            return cur.rowcount == 1

    async def save_feedback(
        self, run_id: UUID, *, owner: str, value: int, sync: RatingSync
    ) -> bool:
        return await asyncio.to_thread(self._save_feedback_sync, run_id, owner, value, sync)

    def _list_sessions_sync(self, owner: str, user: str | None) -> SessionList:
        with self.lock:
            raw_runs = self.conn.execute(
                """
                SELECT id, thread_id, snapshot, rating, rating_sync
                FROM runs WHERE owner = ? ORDER BY position ASC
                """,
                (owner,),
            ).fetchall()
            span_rows = self.conn.execute(
                """
                SELECT s.run_id, s.payload FROM run_spans s
                INNER JOIN runs r ON r.id = s.run_id
                WHERE r.owner = ?
                """,
                (owner,),
            ).fetchall()
            meta_rows = self.conn.execute(
                "SELECT thread_id, title, pinned, forked_from FROM session_meta WHERE owner = ?",
                (owner,),
            ).fetchall()
        parsed_runs = [
            (rid, tid, Snapshot.model_validate_json(snap), rating, sync)
            for rid, tid, snap, rating, sync in raw_runs
        ]
        parsed_spans = [(rid, json.loads(payload)) for rid, payload in span_rows]
        meta = {tid: (title, bool(pinned), forked_from) for tid, title, pinned, forked_from in meta_rows}
        return _aggregate_sessions(parsed_runs, parsed_spans, user, meta)

    async def list_sessions(self, owner: str, *, user: str | None = None) -> SessionList:
        return await asyncio.to_thread(self._list_sessions_sync, owner, user)

    def _get_session_sync(self, thread_id: UUID, *, owner: str) -> SessionDetail | None:
        with self.lock:
            raw_runs = self.conn.execute(
                """
                SELECT snapshot FROM runs
                WHERE thread_id = ? AND owner = ?
                ORDER BY position ASC
                """,
                (str(thread_id), owner),
            ).fetchall()
            if not raw_runs:
                return None
            meta_row = self.conn.execute(
                "SELECT title, pinned, forked_from FROM session_meta WHERE thread_id = ? AND owner = ?",
                (str(thread_id), owner),
            ).fetchone()
            cp_tuple = self.checkpointer.get_tuple({"configurable": {"thread_id": str(thread_id)}})
        snapshots = [Snapshot.model_validate_json(row[0]) for row in raw_runs]
        meta = (meta_row[0], bool(meta_row[1]), meta_row[2]) if meta_row else None
        cp_id = None
        channel_values = None
        if cp_tuple is not None:
            cp_id = cp_tuple.config.get("configurable", {}).get("checkpoint_id")
            channel_values = cp_tuple.checkpoint.get("channel_values")
        return _build_session_detail(
            thread_id,
            snapshots,
            meta,
            checkpoint_id=cp_id,
            channel_values=channel_values,
        )

    async def get_session(self, thread_id: UUID, *, owner: str) -> SessionDetail | None:
        return await asyncio.to_thread(self._get_session_sync, thread_id, owner=owner)

    def _update_session_sync(
        self, thread_id: UUID, *, owner: str, title: str | None = None, pinned: bool | None = None
    ) -> bool:
        with self.lock, self.conn:
            exists = self.conn.execute(
                "SELECT 1 FROM runs WHERE thread_id = ? AND owner = ? LIMIT 1",
                (str(thread_id), owner),
            ).fetchone()
            if not exists:
                return False
            current = self.conn.execute(
                "SELECT title, pinned FROM session_meta WHERE thread_id = ? AND owner = ?",
                (str(thread_id), owner),
            ).fetchone()
            next_title = title if title is not None else (current[0] if current else None)
            next_pinned = (
                int(pinned) if pinned is not None else (int(current[1]) if current else 0)
            )
            self.conn.execute(
                """
                INSERT INTO session_meta (thread_id, owner, title, pinned, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(thread_id, owner) DO UPDATE SET
                    title = excluded.title,
                    pinned = excluded.pinned,
                    updated_at = excluded.updated_at
                """,
                (str(thread_id), owner, next_title, next_pinned, time.time()),
            )
            return True

    async def update_session(
        self, thread_id: UUID, *, owner: str, title: str | None = None, pinned: bool | None = None
    ) -> bool:
        return await asyncio.to_thread(
            self._update_session_sync, thread_id, owner=owner, title=title, pinned=pinned
        )

    def _set_session_title_if_empty_sync(self, thread_id: UUID, *, owner: str, title: str) -> bool:
        with self.lock, self.conn:
            exists = self.conn.execute(
                "SELECT 1 FROM runs WHERE thread_id = ? AND owner = ? LIMIT 1",
                (str(thread_id), owner),
            ).fetchone()
            if not exists:
                return False
            current = self.conn.execute(
                "SELECT title, pinned FROM session_meta WHERE thread_id = ? AND owner = ?",
                (str(thread_id), owner),
            ).fetchone()
            if current and current[0] and str(current[0]).strip():
                return False
            pinned = int(current[1]) if current else 0
            self.conn.execute(
                """
                INSERT INTO session_meta (thread_id, owner, title, pinned, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(thread_id, owner) DO UPDATE SET
                    title = CASE WHEN title IS NULL OR trim(title) = '' THEN excluded.title ELSE title END,
                    updated_at = excluded.updated_at
                """,
                (str(thread_id), owner, title, pinned, time.time()),
            )
            return True

    async def set_session_title_if_empty(self, thread_id: UUID, *, owner: str, title: str) -> bool:
        return await asyncio.to_thread(
            self._set_session_title_if_empty_sync, thread_id, owner=owner, title=title
        )

    def _delete_session_sync(self, thread_id: UUID, *, owner: str) -> bool:
        with self.lock, self.conn:
            run_ids = [
                row[0]
                for row in self.conn.execute(
                    "SELECT id FROM runs WHERE thread_id = ? AND owner = ?",
                    (str(thread_id), owner),
                ).fetchall()
            ]
            if not run_ids:
                return False
            placeholders = ",".join("?" for _ in run_ids)
            self.conn.execute(f"DELETE FROM run_spans WHERE run_id IN ({placeholders})", run_ids)
            self.conn.execute(
                "DELETE FROM runs WHERE thread_id = ? AND owner = ?",
                (str(thread_id), owner),
            )
            self.conn.execute(
                "DELETE FROM session_meta WHERE thread_id = ? AND owner = ?",
                (str(thread_id), owner),
            )
            self.checkpointer.delete_thread(str(thread_id))
            return True

    async def delete_session(self, thread_id: UUID, *, owner: str) -> bool:
        return await asyncio.to_thread(self._delete_session_sync, thread_id, owner=owner)

    def _fork_session_sync(
        self,
        source_thread_id: UUID,
        *,
        owner: str,
        up_to_run_id: UUID | None = None,
        title: str | None = None,
    ) -> dict[str, object] | None:
        with self.lock, self.conn:
            raw_runs = self.conn.execute(
                """
                SELECT id, snapshot, rating, rating_sync
                FROM runs WHERE thread_id = ? AND owner = ?
                ORDER BY position ASC
                """,
                (str(source_thread_id), owner),
            ).fetchall()
            if not raw_runs:
                return None

            selected: list[tuple[str, Snapshot, int | None, str | None]] = []
            for rid, snap_json, rating, rating_sync in raw_runs:
                selected.append((rid, Snapshot.model_validate_json(snap_json), rating, rating_sync))
                if up_to_run_id is not None and rid == str(up_to_run_id):
                    break
            if up_to_run_id is not None and selected[-1][0] != str(up_to_run_id):
                return None

            new_thread_id = uuid4()
            target_checkpoint = next(
                (snap.checkpoint_id for _, snap, _, _ in reversed(selected) if snap.checkpoint_id),
                None,
            )
            forked_checkpoint = self.checkpointer.fork_thread(
                str(source_thread_id),
                str(new_thread_id),
                up_to_checkpoint_id=target_checkpoint,
            )

            now = time.time()
            new_run_ids: list[str] = []
            for _, snap, _, _ in selected:
                new_id = uuid4()
                cloned = snap.model_copy(
                    update={"id": new_id, "thread_id": new_thread_id}
                )
                self.conn.execute(
                    """
                    INSERT INTO runs (
                        id, thread_id, owner, revision, snapshot, remote_run_id,
                        trace_headers, operation_id, approved, rating, rating_sync, updated_at
                    ) VALUES (?, ?, ?, ?, ?, NULL, '{}', NULL, NULL, NULL, NULL, ?)
                    """,
                    (
                        str(new_id),
                        str(new_thread_id),
                        owner,
                        cloned.revision,
                        cloned.model_dump_json(),
                        now,
                    ),
                )
                new_run_ids.append(str(new_id))

            meta_row = self.conn.execute(
                "SELECT title FROM session_meta WHERE thread_id = ? AND owner = ?",
                (str(source_thread_id), owner),
            ).fetchone()
            base_title = (meta_row[0] if meta_row and meta_row[0] else selected[0][1].prompt[:56]).strip()
            fork_title = (title.strip() if title and title.strip() else f"{base_title} (fork)")[:64]
            self.conn.execute(
                """
                INSERT INTO session_meta (thread_id, owner, title, pinned, forked_from, updated_at)
                VALUES (?, ?, ?, 0, ?, ?)
                """,
                (str(new_thread_id), owner, fork_title, str(source_thread_id), now),
            )
            return {
                "session_id": str(new_thread_id),
                "title": fork_title,
                "runs": new_run_ids,
                "checkpoint_id": forked_checkpoint,
                "forked_from": str(source_thread_id),
            }

    async def fork_session(
        self,
        source_thread_id: UUID,
        *,
        owner: str,
        up_to_run_id: UUID | None = None,
        title: str | None = None,
    ) -> dict[str, object] | None:
        return await asyncio.to_thread(
            self._fork_session_sync,
            source_thread_id,
            owner=owner,
            up_to_run_id=up_to_run_id,
            title=title,
        )

    def _overview_sync(self, owner: str) -> OverviewRows:
        with self.lock:
            raw_runs = self.conn.execute(
                "SELECT snapshot, rating FROM runs WHERE owner = ? ORDER BY position ASC", (owner,)
            ).fetchall()
            span_rows = self.conn.execute(
                """
                SELECT s.run_id, s.start_ns, s.payload FROM run_spans s
                INNER JOIN runs r ON r.id = s.run_id
                WHERE r.owner = ?
                """,
                (owner,),
            ).fetchall()
        return (
            [(Snapshot.model_validate_json(snap), rating) for snap, rating in raw_runs],
            [(rid, start, json.loads(payload)) for rid, start, payload in span_rows],
        )

    async def overview_rows(self, owner: str) -> OverviewRows:
        return await asyncio.to_thread(self._overview_sync, owner)

    def _create_user_session_sync(
        self, token_hash: str, owner: str, username: str, expires_at: float | None
    ) -> None:
        now = time.time()
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (now,))
            self.conn.execute(
                """
                INSERT OR REPLACE INTO user_sessions (token_hash, owner, username, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (token_hash, owner, username, now, expires_at),
            )

    async def create_user_session(
        self, token_hash: str, owner: str, username: str, expires_at: float | None = None
    ) -> None:
        await asyncio.to_thread(self._create_user_session_sync, token_hash, owner, username, expires_at)

    def _get_user_session_sync(self, token_hash: str) -> tuple[str, str] | None:
        with self.lock:
            row = self.conn.execute(
                """
                SELECT owner, username FROM user_sessions
                WHERE token_hash = ? AND (expires_at IS NULL OR expires_at > ?)
                """,
                (token_hash, time.time()),
            ).fetchone()
        return (row[0], row[1]) if row else None

    async def get_user_session(self, token_hash: str) -> tuple[str, str] | None:
        return await asyncio.to_thread(self._get_user_session_sync, token_hash)

    def _delete_user_session_sync(self, token_hash: str) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM user_sessions WHERE token_hash = ?", (token_hash,))

    async def delete_user_session(self, token_hash: str) -> None:
        await asyncio.to_thread(self._delete_user_session_sync, token_hash)

    def _provider_settings_sync(self, owner: str) -> dict[str, ProviderSettings]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT provider_id, discovery_enabled, models FROM provider_settings WHERE owner = ?",
                (owner,),
            ).fetchall()
        return {
            provider_id: ProviderSettings(
                discovery_enabled=None if enabled is None else bool(enabled),
                models=None if models is None else json.loads(models),
            )
            for provider_id, enabled, models in rows
        }

    async def provider_settings(self, owner: str) -> dict[str, ProviderSettings]:
        """One user's settings by provider ID. Providers without a row follow the server."""
        return await asyncio.to_thread(self._provider_settings_sync, owner)

    def _save_provider_settings_sync(self, owner: str, provider_id: str, change: ProviderSettings) -> None:
        models = None if change.models is None else json.dumps(change.models)
        with self.lock, self.conn:
            self.conn.execute(
                """
                INSERT INTO provider_settings (owner, provider_id, discovery_enabled, models, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (owner, provider_id) DO UPDATE SET
                    discovery_enabled = CASE WHEN ? THEN excluded.discovery_enabled ELSE discovery_enabled END,
                    models = CASE WHEN ? THEN excluded.models ELSE models END,
                    updated_at = excluded.updated_at
                """,
                (
                    owner, provider_id, change.discovery_enabled, models, time.time(),
                    "discovery_enabled" in change.model_fields_set,
                    "models" in change.model_fields_set,
                ),
            )
            self.conn.execute(
                """
                DELETE FROM provider_settings WHERE owner = ? AND provider_id = ?
                    AND discovery_enabled IS NULL AND models IS NULL
                """,
                (owner, provider_id),
            )

    async def save_provider_settings(self, owner: str, provider_id: str, change: ProviderSettings) -> None:
        """Change only the fields that `change` sets. None goes back to the server's initial value."""
        await asyncio.to_thread(self._save_provider_settings_sync, owner, provider_id, change)


class PostgresRuns:
    """Shared PostgreSQL product run store for FastAPI replicas."""

    checkpointer = None

    def __init__(self, url: str, *, recovery: bool):
        from psycopg_pool import AsyncConnectionPool

        self.pool = AsyncConnectionPool(url, open=False, min_size=1, max_size=8)
        self.recovery = recovery
        self._ready = False

    async def setup(self, active_ids: set[UUID] | None = None):
        async with self.pool.connection() as conn:
            await conn.execute("SELECT pg_advisory_xact_lock(1904246037)")
            await conn.execute("CREATE SCHEMA IF NOT EXISTS workbench")
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workbench.runs (
                    id uuid PRIMARY KEY,
                    thread_id uuid NOT NULL,
                    position bigint GENERATED ALWAYS AS IDENTITY,
                    revision bigint NOT NULL,
                    snapshot jsonb NOT NULL,
                    remote_run_id text,
                    trace_headers jsonb NOT NULL DEFAULT '{}'
                )
                """
            )
            await conn.execute(
                """
                CREATE INDEX IF NOT EXISTS runs_thread_position
                    ON workbench.runs (thread_id, position DESC)
                """
            )
            cursor = await conn.execute(
                "SELECT to_regclass('workbench.run_events') IS NULL"
            )
            if (await cursor.fetchone())[0]:
                await conn.execute(
                    """
                    CREATE TABLE workbench.run_events (
                        run_id uuid NOT NULL REFERENCES workbench.runs(id) ON DELETE CASCADE,
                        revision bigint NOT NULL,
                        snapshot jsonb NOT NULL,
                        PRIMARY KEY (run_id, revision)
                    )
                    """
                )
                await conn.execute(
                    """
                    INSERT INTO workbench.run_events (run_id, revision, snapshot)
                    SELECT id, revision, snapshot FROM workbench.runs
                    """
                )
            await conn.execute(
                """
                ALTER TABLE workbench.runs
                    ADD COLUMN IF NOT EXISTS operation_id uuid,
                    ADD COLUMN IF NOT EXISTS cancel_requested boolean NOT NULL DEFAULT false,
                    ADD COLUMN IF NOT EXISTS approved boolean,
                    ADD COLUMN IF NOT EXISTS queued_at timestamptz,
                    ADD COLUMN IF NOT EXISTS owner text NOT NULL DEFAULT 'default',
                    ADD COLUMN IF NOT EXISTS rating smallint,
                    ADD COLUMN IF NOT EXISTS rating_sync text
                """
            )
            await conn.execute(
                """
                CREATE INDEX IF NOT EXISTS runs_owner_position
                    ON workbench.runs (owner, position DESC)
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workbench.run_spans (
                    trace_id text NOT NULL,
                    span_id text NOT NULL,
                    run_id text,
                    start_ns bigint NOT NULL,
                    payload jsonb NOT NULL,
                    PRIMARY KEY (trace_id, span_id)
                )
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workbench.session_meta (
                    thread_id uuid NOT NULL,
                    owner text NOT NULL DEFAULT 'default',
                    title text,
                    pinned boolean NOT NULL DEFAULT false,
                    forked_from uuid,
                    updated_at timestamptz NOT NULL DEFAULT now(),
                    PRIMARY KEY (thread_id, owner)
                )
                """
            )
            await conn.execute(
                """
                CREATE INDEX IF NOT EXISTS run_spans_run_idx
                    ON workbench.run_spans (run_id, start_ns)
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workbench.user_sessions (
                    token_hash text PRIMARY KEY,
                    owner text NOT NULL,
                    username text NOT NULL,
                    created_at timestamptz NOT NULL DEFAULT now(),
                    expires_at timestamptz
                )
                """
            )
            await conn.execute(
                "ALTER TABLE workbench.user_sessions ADD COLUMN IF NOT EXISTS expires_at timestamptz"
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workbench.provider_settings (
                    owner text NOT NULL,
                    provider_id text NOT NULL,
                    discovery_enabled boolean,
                    models jsonb,
                    updated_at timestamptz NOT NULL DEFAULT now(),
                    PRIMARY KEY (owner, provider_id)
                )
                """
            )
            if self.recovery:
                # Aegra 0.13.3 creates server-side run IDs and persists its run config.
                await conn.execute(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS workbench_operation_id
                    ON public.runs ((config #>> '{configurable,workbench_operation_id}'))
                    WHERE config #>> '{configurable,workbench_operation_id}' IS NOT NULL
                    """
                )
                await conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS workbench_pending_runs ON workbench.runs (queued_at)
                    WHERE operation_id IS NOT NULL AND snapshot->>'status' = 'running'
                    """
                )
        self._ready = True

    async def create(
        self,
        snapshot: Snapshot,
        *,
        follow_up: bool,
        plan_update: WorkflowPlanUpdate | None = None,
        owner: str = "default",
        check_model: bool = False,
        active_ids: set[UUID] | None = None,
    ) -> UUID | None:
        from psycopg.types.json import Jsonb

        operation_id = uuid4() if self.recovery else None
        async with self.pool.connection() as conn:
            previous = None
            if follow_up:
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (str(snapshot.thread_id),),
                )
                cursor = await conn.execute(
                    """
                    SELECT snapshot, owner FROM workbench.runs WHERE thread_id = %s
                    ORDER BY position DESC LIMIT 1
                    """,
                    (snapshot.thread_id,),
                )
                row = await cursor.fetchone()
                if not row or row[1] != owner:
                    raise ThreadNotFound
                previous = Snapshot.model_validate(row[0])
                if previous.kind != "chat" or snapshot.kind != "chat":
                    raise ThreadNotFound
                if not previous.can_continue_chat:
                    raise RunConflict
                if check_model and (
                    previous.model_label != snapshot.model_label
                    or previous.provider != snapshot.provider
                ):
                    raise ModelMismatch
            if snapshot.kind == "chat":
                snapshot.initialize_plan(previous, plan_update)
            inserted = await conn.execute(
                """
                INSERT INTO workbench.runs (id, thread_id, owner, revision, snapshot, operation_id, queued_at)
                VALUES (%s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    snapshot.id,
                    snapshot.thread_id,
                    owner,
                    snapshot.revision,
                    Jsonb(snapshot.model_dump(mode="json")),
                    operation_id,
                ),
            )
            if inserted.rowcount != 1:
                raise RunConflict
            await self.record_event(conn, snapshot)
        return operation_id

    async def get(self, run_id: UUID, *, owner: str | None = None) -> StoredRun | None:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(
                """
                SELECT snapshot, remote_run_id, trace_headers, operation_id, approved,
                       owner, rating, rating_sync
                FROM workbench.runs WHERE id = %s
                """,
                (run_id,),
            )
            row = await cursor.fetchone()
        if not row:
            return None
        if owner is not None and row[5] != owner:
            return None
        return StoredRun(Snapshot.model_validate(row[0]), *row[1:])

    async def save(self, run: StoredRun):
        from psycopg.types.json import Jsonb

        snapshot = run.snapshot
        async with self.pool.connection() as conn:
            result = await conn.execute(
                """
                UPDATE workbench.runs
                SET revision = %s, snapshot = %s, remote_run_id = %s, trace_headers = %s,
                    queued_at = CASE WHEN operation_id IS DISTINCT FROM %s THEN now() ELSE queued_at END,
                    operation_id = %s, approved = %s, cancel_requested = false
                WHERE id = %s AND revision = %s
                  AND (NOT cancel_requested OR %s = 'cancelled')
                """,
                (
                    snapshot.revision,
                    Jsonb(snapshot.model_dump(mode="json")),
                    run.remote_run_id,
                    Jsonb(run.trace_headers),
                    run.operation_id,
                    run.operation_id,
                    run.approved,
                    snapshot.id,
                    snapshot.revision - 1,
                    snapshot.status,
                ),
            )
            if result.rowcount != 1:
                raise RunConflict
            await self.record_event(conn, snapshot)

    async def request_cancel(self, run_id: UUID, operation_id: UUID, owner: str) -> bool:
        """Fence stale writes before the claim holder interrupts Aegra."""
        async with self.pool.connection() as conn:
            result = await conn.execute(
                """
                UPDATE workbench.runs SET cancel_requested = true
                WHERE id = %s AND operation_id = %s AND owner = %s
                  AND snapshot->>'status' = 'running'
                """,
                (run_id, operation_id, owner),
            )
            return result.rowcount == 1

    async def release_cancel(self, run_id: UUID, operation_id: UUID) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                """
                UPDATE workbench.runs SET cancel_requested = false
                WHERE id = %s AND operation_id = %s AND cancel_requested
                """,
                (run_id, operation_id),
            )

    async def cancellation_requested(self, run_id: UUID, operation_id: UUID) -> bool:
        async with self.pool.connection() as conn:
            result = await conn.execute(
                """
                SELECT 1 FROM workbench.runs
                WHERE id = %s AND operation_id = %s AND cancel_requested
                """,
                (run_id, operation_id),
            )
            return await result.fetchone() is not None

    @asynccontextmanager
    async def claim(self, run_id: UUID):
        async with self.pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s, 27))", (str(run_id),)
            )
            acquired = (await cursor.fetchone())[0]
            try:
                await conn.commit()
                yield acquired
            finally:
                if acquired:
                    await conn.execute(
                        "SELECT pg_advisory_unlock(hashtextextended(%s, 27))",
                        (str(run_id),),
                    )

    async def recoverable(self, waterline) -> list[tuple]:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(
                """
                SELECT id, queued_at FROM workbench.runs
                WHERE operation_id IS NOT NULL AND snapshot->>'status' = 'running'
                  AND queued_at < now() - interval '1 second'
                  AND (%s::timestamptz IS NULL OR (queued_at, id) > (%s::timestamptz, %s::uuid))
                ORDER BY queued_at, id LIMIT 32
                """,
                (waterline[1], waterline[1], waterline[0]),
            )
            return await cursor.fetchall()

    async def find_remote(self, operation_id: UUID) -> str | None:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(
                """
                SELECT run_id FROM public.runs
                WHERE config #>> '{configurable,workbench_operation_id}' = %s
                """,
                (str(operation_id),),
            )
            row = await cursor.fetchone()
            return row[0] if row else None

    async def link_remote(self, run: StoredRun):
        from psycopg.types.json import Jsonb

        async with self.pool.connection() as conn:
            await conn.execute(
                """
                UPDATE workbench.runs SET remote_run_id = %s, trace_headers = %s
                WHERE id = %s AND operation_id = %s
                """,
                (
                    run.remote_run_id,
                    Jsonb(run.trace_headers),
                    run.snapshot.id,
                    run.operation_id,
                ),
            )

    @staticmethod
    async def record_event(conn, snapshot: Snapshot):
        from psycopg.types.json import Jsonb

        await conn.execute(
            "INSERT INTO workbench.run_events (run_id, revision, snapshot) VALUES (%s, %s, %s)",
            (snapshot.id, snapshot.revision, Jsonb(snapshot.model_dump(mode="json"))),
        )

    async def events_after(self, run_id: UUID, cursor: int) -> list[Snapshot]:
        async with self.pool.connection() as conn:
            result = await conn.execute(
                """
                SELECT snapshot FROM workbench.run_events WHERE run_id = %s AND revision > %s
                ORDER BY revision LIMIT 64
                """,
                (run_id, cursor),
            )
            return [Snapshot.model_validate(row[0]) for row in await result.fetchall()]

    def record_span(
        self, trace_id: str, run_id: str | None, start_ns: int, row: dict
    ) -> None:
        if not self._ready or not trace_id or not row.get("id"):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(self._insert_span(trace_id, str(row["id"]), run_id, start_ns, row))

    async def _insert_span(
        self, trace_id: str, span_id: str, run_id: str | None, start_ns: int, row: dict
    ) -> None:
        from psycopg.types.json import Jsonb

        try:
            async with self.pool.connection() as conn:
                await conn.execute(
                    """
                    INSERT INTO workbench.run_spans (trace_id, span_id, run_id, start_ns, payload)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (trace_id, span_id) DO UPDATE SET payload = EXCLUDED.payload
                    """,
                    (trace_id, span_id, run_id, int(start_ns), Jsonb(row)),
                )
        except Exception:
            pass

    async def read_spans(self, trace_id: str | None, run_id: str) -> list[dict]:
        if not trace_id:
            return []
        async with self.pool.connection() as conn:
            cursor = await conn.execute(
                """
                SELECT payload FROM workbench.run_spans
                WHERE trace_id = %s AND run_id = %s
                ORDER BY start_ns ASC
                """,
                (trace_id, run_id),
            )
            return [row[0] for row in await cursor.fetchall()]

    async def save_feedback(
        self, run_id: UUID, *, owner: str, value: int, sync: RatingSync
    ) -> bool:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                """
                UPDATE workbench.runs SET rating = %s, rating_sync = %s
                WHERE id = %s AND owner = %s
                """,
                (value, sync, run_id, owner),
            )
            return cur.rowcount == 1

    async def list_sessions(self, owner: str, *, user: str | None = None) -> SessionList:
        async with self.pool.connection() as conn:
            run_cur = await conn.execute(
                """
                SELECT id::text, thread_id::text, snapshot, rating, rating_sync
                FROM workbench.runs WHERE owner = %s ORDER BY position ASC
                """,
                (owner,),
            )
            raw_runs = await run_cur.fetchall()
            span_cur = await conn.execute(
                """
                SELECT s.run_id, s.payload FROM workbench.run_spans s
                INNER JOIN workbench.runs r ON r.id::text = s.run_id
                WHERE r.owner = %s
                """,
                (owner,),
            )
            span_rows = await span_cur.fetchall()
            meta_cur = await conn.execute(
                """
                SELECT thread_id::text, title, pinned, forked_from::text
                FROM workbench.session_meta WHERE owner = %s
                """,
                (owner,),
            )
            meta_rows = await meta_cur.fetchall()
        parsed_runs = [
            (rid, tid, Snapshot.model_validate(snap), rating, sync)
            for rid, tid, snap, rating, sync in raw_runs
        ]
        parsed_spans = [(rid, payload) for rid, payload in span_rows]
        meta = {
            tid: (title, bool(pinned), forked_from)
            for tid, title, pinned, forked_from in meta_rows
        }
        return _aggregate_sessions(parsed_runs, parsed_spans, user, meta)

    async def get_session(self, thread_id: UUID, *, owner: str) -> SessionDetail | None:
        async with self.pool.connection() as conn:
            run_cur = await conn.execute(
                """
                SELECT snapshot FROM workbench.runs
                WHERE thread_id = %s AND owner = %s
                ORDER BY position ASC
                """,
                (thread_id, owner),
            )
            raw_runs = await run_cur.fetchall()
            if not raw_runs:
                return None
            meta_cur = await conn.execute(
                """
                SELECT title, pinned, forked_from::text
                FROM workbench.session_meta
                WHERE thread_id = %s AND owner = %s
                """,
                (thread_id, owner),
            )
            meta_row = await meta_cur.fetchone()
        snapshots = [Snapshot.model_validate(row[0]) for row in raw_runs]
        meta = (meta_row[0], bool(meta_row[1]), meta_row[2]) if meta_row else None
        return _build_session_detail(thread_id, snapshots, meta)

    async def update_session(
        self, thread_id: UUID, *, owner: str, title: str | None = None, pinned: bool | None = None
    ) -> bool:
        async with self.pool.connection() as conn:
            exists = await (
                await conn.execute(
                    "SELECT 1 FROM workbench.runs WHERE thread_id = %s AND owner = %s LIMIT 1",
                    (thread_id, owner),
                )
            ).fetchone()
            if not exists:
                return False
            current = await (
                await conn.execute(
                    "SELECT title, pinned FROM workbench.session_meta WHERE thread_id = %s AND owner = %s",
                    (thread_id, owner),
                )
            ).fetchone()
            next_title = title if title is not None else (current[0] if current else None)
            next_pinned = (
                bool(pinned) if pinned is not None else (bool(current[1]) if current else False)
            )
            await conn.execute(
                """
                INSERT INTO workbench.session_meta (thread_id, owner, title, pinned, updated_at)
                VALUES (%s, %s, %s, %s, now())
                ON CONFLICT (thread_id, owner) DO UPDATE SET
                    title = EXCLUDED.title,
                    pinned = EXCLUDED.pinned,
                    updated_at = EXCLUDED.updated_at
                """,
                (thread_id, owner, next_title, next_pinned),
            )
            return True

    async def set_session_title_if_empty(self, thread_id: UUID, *, owner: str, title: str) -> bool:
        async with self.pool.connection() as conn:
            exists = await (
                await conn.execute(
                    "SELECT 1 FROM workbench.runs WHERE thread_id = %s AND owner = %s LIMIT 1",
                    (thread_id, owner),
                )
            ).fetchone()
            if not exists:
                return False
            current = await (
                await conn.execute(
                    "SELECT title, pinned FROM workbench.session_meta WHERE thread_id = %s AND owner = %s",
                    (thread_id, owner),
                )
            ).fetchone()
            if current and current[0] and str(current[0]).strip():
                return False
            pinned = bool(current[1]) if current else False
            await conn.execute(
                """
                INSERT INTO workbench.session_meta (thread_id, owner, title, pinned, updated_at)
                VALUES (%s, %s, %s, %s, now())
                ON CONFLICT (thread_id, owner) DO UPDATE SET
                    title = CASE WHEN workbench.session_meta.title IS NULL OR btrim(workbench.session_meta.title) = ''
                        THEN EXCLUDED.title ELSE workbench.session_meta.title END,
                    updated_at = EXCLUDED.updated_at
                """,
                (thread_id, owner, title, pinned),
            )
            return True

    async def delete_session(self, thread_id: UUID, *, owner: str) -> bool:
        async with self.pool.connection() as conn:
            await conn.execute(
                """
                DELETE FROM workbench.run_spans s
                USING workbench.runs r
                WHERE s.run_id = r.id::text AND r.thread_id = %s AND r.owner = %s
                """,
                (thread_id, owner),
            )
            cur = await conn.execute(
                "DELETE FROM workbench.runs WHERE thread_id = %s AND owner = %s",
                (thread_id, owner),
            )
            await conn.execute(
                "DELETE FROM workbench.session_meta WHERE thread_id = %s AND owner = %s",
                (thread_id, owner),
            )
            return cur.rowcount > 0

    async def fork_session(
        self,
        source_thread_id: UUID,
        *,
        owner: str,
        up_to_run_id: UUID | None = None,
        title: str | None = None,
    ) -> dict[str, object] | None:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                """
                SELECT id::text, snapshot FROM workbench.runs
                WHERE thread_id = %s AND owner = %s
                ORDER BY position ASC
                """,
                (source_thread_id, owner),
            )
            raw_runs = await cur.fetchall()
            if not raw_runs:
                return None

            selected: list[tuple[str, Snapshot]] = []
            for rid, snap_data in raw_runs:
                selected.append((rid, Snapshot.model_validate(snap_data)))
                if up_to_run_id is not None and rid == str(up_to_run_id):
                    break
            if up_to_run_id is not None and selected[-1][0] != str(up_to_run_id):
                return None

            new_thread_id = uuid4()
            new_run_ids: list[str] = []
            for _, snap in selected:
                new_id = uuid4()
                cloned = snap.model_copy(update={"id": new_id, "thread_id": new_thread_id})
                await conn.execute(
                    """
                    INSERT INTO workbench.runs (id, thread_id, owner, revision, snapshot)
                    VALUES (%s, %s, %s, %s, %s::jsonb)
                    """,
                    (new_id, new_thread_id, owner, cloned.revision, cloned.model_dump_json()),
                )
                new_run_ids.append(str(new_id))

            meta_row = await (
                await conn.execute(
                    "SELECT title FROM workbench.session_meta WHERE thread_id = %s AND owner = %s",
                    (source_thread_id, owner),
                )
            ).fetchone()
            base_title = (
                meta_row[0] if meta_row and meta_row[0] else selected[0][1].prompt[:56]
            ).strip()
            fork_title = (title.strip() if title and title.strip() else f"{base_title} (fork)")[:64]
            await conn.execute(
                """
                INSERT INTO workbench.session_meta (thread_id, owner, title, pinned, forked_from, updated_at)
                VALUES (%s, %s, %s, false, %s, now())
                """,
                (new_thread_id, owner, fork_title, source_thread_id),
            )
            return {
                "session_id": str(new_thread_id),
                "title": fork_title,
                "runs": new_run_ids,
                "checkpoint_id": None,
                "forked_from": str(source_thread_id),
            }

    async def overview_rows(self, owner: str) -> OverviewRows:
        async with self.pool.connection() as conn:
            run_cur = await conn.execute(
                "SELECT snapshot, rating FROM workbench.runs WHERE owner = %s ORDER BY position ASC",
                (owner,),
            )
            raw_runs = await run_cur.fetchall()
            span_cur = await conn.execute(
                """
                SELECT s.run_id, s.start_ns, s.payload FROM workbench.run_spans s
                INNER JOIN workbench.runs r ON r.id::text = s.run_id
                WHERE r.owner = %s
                """,
                (owner,),
            )
            span_rows = await span_cur.fetchall()
        return (
            [(Snapshot.model_validate(snap), rating) for snap, rating in raw_runs],
            [(rid, start, payload) for rid, start, payload in span_rows],
        )

    async def create_user_session(
        self, token_hash: str, owner: str, username: str, expires_at: float | None = None
    ) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("DELETE FROM workbench.user_sessions WHERE expires_at <= now()")
            await conn.execute(
                """
                INSERT INTO workbench.user_sessions (token_hash, owner, username, expires_at)
                VALUES (%s, %s, %s, to_timestamp(%s))
                ON CONFLICT (token_hash) DO UPDATE SET owner = EXCLUDED.owner,
                    username = EXCLUDED.username, expires_at = EXCLUDED.expires_at
                """,
                (token_hash, owner, username, expires_at),
            )

    async def get_user_session(self, token_hash: str) -> tuple[str, str] | None:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                """
                SELECT owner, username FROM workbench.user_sessions
                WHERE token_hash = %s AND (expires_at IS NULL OR expires_at > now())
                """,
                (token_hash,),
            )
            row = await cur.fetchone()
            return (row[0], row[1]) if row else None

    async def delete_user_session(self, token_hash: str) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                "DELETE FROM workbench.user_sessions WHERE token_hash = %s",
                (token_hash,),
            )

    async def provider_settings(self, owner: str) -> dict[str, ProviderSettings]:
        """One user's settings by provider ID. Providers without a row follow the server."""
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                """
                SELECT provider_id, discovery_enabled, models
                FROM workbench.provider_settings WHERE owner = %s
                """,
                (owner,),
            )
            return {
                provider_id: ProviderSettings(discovery_enabled=enabled, models=models)
                for provider_id, enabled, models in await cur.fetchall()
            }

    async def save_provider_settings(self, owner: str, provider_id: str, change: ProviderSettings) -> None:
        """Change only the fields that `change` sets. None goes back to the server's initial value."""
        from psycopg.types.json import Jsonb

        async with self.pool.connection() as conn:
            await conn.execute(
                """
                INSERT INTO workbench.provider_settings AS saved (owner, provider_id, discovery_enabled, models)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (owner, provider_id) DO UPDATE SET
                    discovery_enabled =
                        CASE WHEN %s THEN EXCLUDED.discovery_enabled ELSE saved.discovery_enabled END,
                    models = CASE WHEN %s THEN EXCLUDED.models ELSE saved.models END,
                    updated_at = now()
                """,
                (
                    owner, provider_id, change.discovery_enabled,
                    None if change.models is None else Jsonb(change.models),
                    "discovery_enabled" in change.model_fields_set,
                    "models" in change.model_fields_set,
                ),
            )
            await conn.execute(
                """
                DELETE FROM workbench.provider_settings WHERE owner = %s AND provider_id = %s
                    AND discovery_enabled IS NULL AND models IS NULL
                """,
                (owner, provider_id),
            )
