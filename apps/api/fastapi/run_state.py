"""Shared product run state for FastAPI replicas using Aegra."""

import json
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, JsonValue

from agent_workbench_core.workflow_execution import WorkflowExecution
from agent_workbench_core.workflow_plan import (
    TaskProgress, WorkflowPlan, WorkflowPlanUpdate, WorkflowTask, reconcile_task_progress,
)

Kind = Literal["chat", "pipeline"]
Status = Literal["running", "waiting", "completed", "rejected", "cancelled", "failed"]
TERMINAL = {"completed", "rejected", "cancelled", "failed"}


class WorkflowLog(BaseModel):
    node_id: str
    revision: int
    message: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


def tool_result_text(content) -> str:
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)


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


class Snapshot(BaseModel):
    id: UUID
    thread_id: UUID
    kind: Kind
    prompt: str
    status: Status = "running"
    output: str = ""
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

    def node_changes(self, node: str, state: str, *, artifact: str | None = None) -> dict:
        changes = {"workflow_nodes": {**self.workflow_nodes, node: state}}
        if self.workflow_nodes.get(node) != state:
            changes["workflow_logs"] = [*self.workflow_logs, WorkflowLog(
                node_id=node, revision=self.revision + 1,
                message={"running": "Task started.", "done": "Task completed.", "skipped": "Branch skipped."}[state],
            )]
        if artifact is not None:
            changes["workflow_artifacts"] = {**self.workflow_artifacts, "draft.txt": artifact}
        return changes

    def initialize_plan(
        self, previous: "Snapshot | None", update: WorkflowPlanUpdate | None,
    ) -> None:
        prior_tasks = (previous.workflow_tasks or []) if previous else []
        plan = (previous.workflow_plan if previous else None) or WorkflowPlan()
        if self.workflow_tasks is not None:
            tasks = self.workflow_tasks
            self.todos = [WorkbenchTodo(content=task.content, status=task.status) for task in tasks]
        else:
            if self.todos is None and previous:
                self.todos = previous.todos
                tasks = prior_tasks if previous.workflow_tasks is not None else reconcile_task_progress([], self.todos or [])
            else:
                tasks = reconcile_task_progress(prior_tasks, self.todos) if self.todos is not None else prior_tasks
        if self.todos is not None or update is not None or (previous and previous.workflow_plan):
            self.workflow_tasks = tasks
            self.workflow_plan = plan.revise(tasks, update)

    @property
    def can_continue_chat(self) -> bool:
        return self.kind == "chat" and (
            self.status == "completed" or (self.status in TERMINAL and self.workflow_execution is not None)
        )

    def advance(self, **changes) -> "Snapshot":
        if self.kind == "chat" and self.workflow_execution is None and changes.get("todos") is not None:
            tasks = reconcile_task_progress(self.workflow_tasks or [], changes["todos"])
            changes.update(workflow_tasks=tasks, workflow_plan=(self.workflow_plan or WorkflowPlan()).revise(tasks))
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
                    fallback = "Workflow failed." if next_snapshot.status == "failed" else "Workflow cancelled."
                    messages.append((node, next_snapshot.error or fallback))
        next_snapshot.workflow_logs = [
            *next_snapshot.workflow_logs,
            *(WorkflowLog(node_id=node, revision=next_snapshot.revision, message=message)
              for node, message in messages),
        ]
        return next_snapshot


@dataclass
class StoredRun:
    snapshot: Snapshot
    remote_run_id: str | None = None
    trace_headers: dict[str, str] = field(default_factory=dict)
    operation_id: UUID | None = None
    approved: bool | None = None


class RunConflict(Exception):
    pass


class ThreadNotFound(Exception):
    pass


class PostgresRuns:
    def __init__(self, url: str, *, recovery: bool):
        from psycopg_pool import AsyncConnectionPool

        self.pool = AsyncConnectionPool(url, open=False, min_size=1, max_size=8)
        self.recovery = recovery

    async def setup(self):
        async with self.pool.connection() as conn:
            await conn.execute("SELECT pg_advisory_xact_lock(1904246037)")
            await conn.execute("CREATE SCHEMA IF NOT EXISTS workbench")
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS workbench.runs (
                    id uuid PRIMARY KEY,
                    thread_id uuid NOT NULL,
                    position bigint GENERATED ALWAYS AS IDENTITY,
                    revision bigint NOT NULL,
                    snapshot jsonb NOT NULL,
                    remote_run_id text,
                    trace_headers jsonb NOT NULL DEFAULT '{}'
                )
                """)
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS runs_thread_position
                    ON workbench.runs (thread_id, position DESC)
                """)
            cursor = await conn.execute(
                "SELECT to_regclass('workbench.run_events') IS NULL"
            )
            if (await cursor.fetchone())[0]:
                await conn.execute("""
                    CREATE TABLE workbench.run_events (
                        run_id uuid NOT NULL REFERENCES workbench.runs(id) ON DELETE CASCADE,
                        revision bigint NOT NULL,
                        snapshot jsonb NOT NULL,
                        PRIMARY KEY (run_id, revision)
                    )
                    """)
                await conn.execute("""
                    INSERT INTO workbench.run_events (run_id, revision, snapshot)
                    SELECT id, revision, snapshot FROM workbench.runs
                    """)
            await conn.execute("""
                ALTER TABLE workbench.runs
                    ADD COLUMN IF NOT EXISTS operation_id uuid,
                    ADD COLUMN IF NOT EXISTS approved boolean,
                    ADD COLUMN IF NOT EXISTS queued_at timestamptz
                """)
            if self.recovery:
                # Aegra 0.13.3 creates server-side run IDs and persists its run config.
                await conn.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS workbench_operation_id
                    ON public.runs ((config #>> '{configurable,workbench_operation_id}'))
                    WHERE config #>> '{configurable,workbench_operation_id}' IS NOT NULL
                    """)
                await conn.execute("""
                    CREATE INDEX IF NOT EXISTS workbench_pending_runs ON workbench.runs (queued_at)
                    WHERE operation_id IS NOT NULL AND snapshot->>'status' = 'running'
                    """)

    async def create(self, snapshot: Snapshot, *, follow_up: bool,
                     plan_update: WorkflowPlanUpdate | None = None) -> UUID | None:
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
                    SELECT snapshot FROM workbench.runs WHERE thread_id = %s
                    ORDER BY position DESC LIMIT 1
                    """,
                    (snapshot.thread_id,),
                )
                row = await cursor.fetchone()
                previous = Snapshot.model_validate(row[0]) if row else None
                if not previous or previous.kind != "chat" or snapshot.kind != "chat":
                    raise ThreadNotFound
                if not previous.can_continue_chat:
                    raise RunConflict
            if snapshot.kind == "chat":
                snapshot.initialize_plan(previous, plan_update)
            inserted = await conn.execute(
                """
                INSERT INTO workbench.runs (id, thread_id, revision, snapshot, operation_id, queued_at)
                VALUES (%s, %s, %s, %s, %s, now())
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    snapshot.id,
                    snapshot.thread_id,
                    snapshot.revision,
                    Jsonb(snapshot.model_dump(mode="json")),
                    operation_id,
                ),
            )
            if inserted.rowcount != 1:
                raise RunConflict
            await self.record_event(conn, snapshot)
        return operation_id

    async def get(self, run_id: UUID) -> StoredRun | None:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(
                """
                SELECT snapshot, remote_run_id, trace_headers, operation_id, approved
                FROM workbench.runs WHERE id = %s
                """,
                (run_id,),
            )
            row = await cursor.fetchone()
        if row:
            return StoredRun(Snapshot.model_validate(row[0]), *row[1:])
        return None

    async def save(self, run: StoredRun):
        from psycopg.types.json import Jsonb

        snapshot = run.snapshot
        async with self.pool.connection() as conn:
            result = await conn.execute(
                """
                UPDATE workbench.runs
                SET revision = %s, snapshot = %s, remote_run_id = %s, trace_headers = %s,
                    queued_at = CASE WHEN operation_id IS DISTINCT FROM %s THEN now() ELSE queued_at END,
                    operation_id = %s, approved = %s
                WHERE id = %s AND revision = %s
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
                ),
            )
            if result.rowcount != 1:
                raise RunConflict
            await self.record_event(conn, snapshot)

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
