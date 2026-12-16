"""DAG-aware TodoListMiddleware override with stable IDs, dependency validation, and state guards."""

from __future__ import annotations

from collections import Counter
from typing import Annotated, Any, Literal
from uuid import UUID, uuid5

from langchain.agents.middleware import TodoListMiddleware
from langchain.agents.middleware.todo import PlanningState
from langchain.tools import ToolRuntime
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.types import Command
from pydantic import BaseModel, Field
from typing_extensions import NotRequired

from .workflow_plan import WorkflowDependency, WorkflowPlan, WorkflowPlanUpdate, WorkflowTask

TODO_ID_NAMESPACE = UUID("8b54c2e1-7a91-4d30-9f48-01a2655fdeea")
TodoStatus = Literal["pending", "in_progress", "completed", "failed"]


class DagTodoItem(BaseModel):
    """A single task node in the agent's DAG to-do list."""

    id: str | None = Field(
        default=None,
        description="Stable short task identifier (e.g. 'research', 'draft', 'verify'). Reuse the same id when updating status or wording.",
    )
    content: str = Field(min_length=1, description="Clear, actionable description of the task.")
    status: TodoStatus = Field(default="pending", description="Current task state.")
    depends_on: list[str] = Field(
        default_factory=list,
        description="IDs of predecessor tasks that must be completed before this task can start.",
    )


class DagWriteTodosInput(BaseModel):
    """Input schema for the DAG-aware `write_todos` tool."""

    todos: list[DagTodoItem] = Field(
        description="Full current DAG to-do list with stable ids, statuses, and depends_on predecessors."
    )


class DagPlanningState(PlanningState):
    """Extends LangChain's PlanningState with persisted DAG task metadata."""

    todo_dag: Annotated[NotRequired[list[dict[str, Any]]], lambda _, new: new]


DAG_TODOS_SYSTEM_PROMPT = """## DAG To-Do List (`write_todos`)

Use the `write_todos` tool to create and maintain a dependency-aware DAG to-do list for complex or multi-step work.
- Assign each task a short, stable `id` (e.g. `analyze`, `implement`, `test`) and reuse the same `id` when renaming tasks or updating status.
- Express execution order and parallel branches using `depends_on: ["<predecessor_id>", ...]`. Independent tasks share the same predecessor or have an empty `depends_on`.
- Never introduce cycles or reference unknown task IDs.
- Respect dependency order: a task may only move to `in_progress` or `completed` once every task in its `depends_on` list is `completed`.
- Keep the list continuously updated as you start (`in_progress`), finish (`completed`), or fail (`failed`) tasks so the user sees live progress above the prompt.
- Call `write_todos` at most once per model turn."""

DAG_TODOS_TOOL_DESCRIPTION = (
    "Create or update the session's DAG to-do list with stable task `id`s, `status` "
    "(`pending`, `in_progress`, `completed`, `failed`), and `depends_on` predecessor IDs. "
    "Validates acyclic dependencies and blocks starting tasks whose predecessors are not completed."
)


def stable_task_uuid(raw_id: str) -> UUID:
    try:
        return UUID(raw_id)
    except ValueError:
        return uuid5(TODO_ID_NAMESPACE, raw_id)


def normalize_dag_todos(
    items: list[DagTodoItem],
    previous_dag: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str], list[str]]:
    """Validate DAG topology and predecessor completion rules, returning canonical state."""
    prior = previous_dag or []
    prior_counts = Counter(entry.get("content", "") for entry in prior)
    prior_id_by_content = {
        entry["content"]: entry["id"]
        for entry in prior
        if entry.get("id") and prior_counts[entry.get("content", "")] == 1
    }
    new_counts = Counter(item.content.strip() for item in items)

    used_ids: set[str] = set()
    explicit_ids: set[str] = set()
    for item in items:
        if item.id is not None:
            cleaned = item.id.strip()
            if not cleaned:
                raise ValueError("Task id cannot be empty.")
            if cleaned in explicit_ids:
                raise ValueError(f"Duplicate task id: '{cleaned}'.")
            explicit_ids.add(cleaned)
            used_ids.add(cleaned)

    resolved: list[tuple[str, UUID, str, TodoStatus, list[str]]] = []
    next_index = 1
    for item in items:
        content = item.content.strip()
        if not content:
            raise ValueError("Task content cannot be empty.")
        if item.id is not None:
            item_id = item.id.strip()
        else:
            candidate = prior_id_by_content.get(content) if new_counts[content] == 1 else None
            if candidate and candidate not in used_ids:
                item_id = candidate
            else:
                while f"task-{next_index}" in used_ids:
                    next_index += 1
                item_id = f"task-{next_index}"
                next_index += 1
            used_ids.add(item_id)
        deps = [dep.strip() for dep in item.depends_on if dep and dep.strip()]
        if len(deps) != len(set(deps)):
            raise ValueError(f"Duplicate dependencies on task '{item_id}'.")
        resolved.append((item_id, stable_task_uuid(item_id), content, item.status, deps))

    by_id = {item_id: (task_uuid, content, status, deps) for item_id, task_uuid, content, status, deps in resolved}
    tasks: list[WorkflowTask] = []
    edges: list[WorkflowDependency] = []
    for item_id, task_uuid, content, status, deps in resolved:
        tasks.append(WorkflowTask(task_id=task_uuid, content=content, status=status))
        for dep_id in deps:
            if dep_id not in by_id:
                raise ValueError(f"Task '{item_id}' depends on unknown task '{dep_id}'.")
            edges.append(WorkflowDependency(from_task_id=by_id[dep_id][0], to_task_id=task_uuid))

    # Reuse WorkflowPlan.revise for canonical cycle, self-dependency, and uniqueness checks.
    WorkflowPlan().revise(
        tasks,
        WorkflowPlanUpdate(expected_plan_revision=0, dependencies=tuple(edges)),
    )

    # Strict predecessor enforcement: a task cannot be in_progress or completed until all predecessors complete.
    for item_id, _, _, status, deps in resolved:
        if status in ("in_progress", "completed"):
            unmet = [
                f"'{dep_id}' ({by_id[dep_id][2]})"
                for dep_id in deps
                if by_id[dep_id][2] != "completed"
            ]
            if unmet:
                raise ValueError(
                    f"Cannot set task '{item_id}' to '{status}' before predecessors are completed: {', '.join(unmet)}."
                )

    dag_entries: list[dict[str, Any]] = []
    flat_todos: list[dict[str, str]] = []
    ready_ids: list[str] = []
    blocked_ids: list[str] = []

    for item_id, task_uuid, content, status, deps in resolved:
        dag_entries.append(
            {
                "id": item_id,
                "task_id": str(task_uuid),
                "content": content,
                "status": status,
                "depends_on": deps,
            }
        )
        flat_todos.append({"content": content, "status": status})
        if status == "pending":
            if all(by_id[dep_id][2] == "completed" for dep_id in deps):
                ready_ids.append(item_id)
            else:
                blocked_ids.append(item_id)

    return dag_entries, flat_todos, ready_ids, blocked_ids


def _write_dag_todos(
    runtime: ToolRuntime[Any, Any], todos: list[DagTodoItem]
) -> Command[Any]:
    previous_dag = runtime.state.get("todo_dag") if isinstance(runtime.state, dict) else None
    try:
        dag_entries, flat_todos, ready_ids, blocked_ids = normalize_dag_todos(todos, previous_dag)
    except ValueError as exc:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=f"Error updating DAG todo list: {exc}",
                        tool_call_id=runtime.tool_call_id,
                        status="error",
                    )
                ]
            }
        )

    edge_count = sum(len(entry["depends_on"]) for entry in dag_entries)
    summary_parts = [f"Updated todo list ({len(dag_entries)} tasks, {edge_count} dependencies)."]
    if ready_ids:
        summary_parts.append(f"Ready: {', '.join(ready_ids)}.")
    if blocked_ids:
        summary_parts.append(f"Blocked: {', '.join(blocked_ids)}.")
    return Command(
        update={
            "todos": flat_todos,
            "todo_dag": dag_entries,
            "messages": [
                ToolMessage(" ".join(summary_parts), tool_call_id=runtime.tool_call_id)
            ],
        }
    )


async def _awrite_dag_todos(
    runtime: ToolRuntime[Any, Any], todos: list[DagTodoItem]
) -> Command[Any]:
    return _write_dag_todos(runtime, todos)


class DagTodoMiddleware(TodoListMiddleware):
    """Override LangChain's TodoListMiddleware with a dependency-validated DAG `write_todos` tool."""

    state_schema = DagPlanningState  # type: ignore[assignment]

    def __init__(
        self,
        *,
        system_prompt: str = DAG_TODOS_SYSTEM_PROMPT,
        tool_description: str = DAG_TODOS_TOOL_DESCRIPTION,
    ) -> None:
        super().__init__(system_prompt=system_prompt, tool_description=tool_description)
        self.tools = [
            StructuredTool.from_function(
                name="write_todos",
                description=tool_description,
                func=_write_dag_todos,
                coroutine=_awrite_dag_todos,
                args_schema=DagWriteTodosInput,
                infer_schema=False,
            )
        ]
