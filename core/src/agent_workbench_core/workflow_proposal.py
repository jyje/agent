"""Translate an agent's executable proposal into the shared workflow contract."""

from uuid import uuid4

from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel, Field

from .workflow_execution import BUILTIN_TASK_HANDLERS, TaskStep, WorkflowExecution
from .workflow_plan import WorkflowDependency, WorkflowPlan, WorkflowPlanUpdate, WorkflowTask


class ProposedStep(BaseModel):
    todo_index: int = Field(ge=0, description="Zero-based index in the current to-do list.")
    handler: str
    depends_on: list[int] = Field(default_factory=list, description="Zero-based predecessor indexes.")
    text: str | None = None


class WorkflowProposal(BaseModel):
    titles: list[str]
    steps: list[ProposedStep]

    def bind(self, tasks: list[WorkflowTask], plan: WorkflowPlan) -> WorkflowExecution:
        if self.titles != [task.content for task in tasks]:
            raise ValueError("The to-do list changed after the proposal.")
        ids = [task.task_id for task in tasks]
        if not ids or sorted(step.todo_index for step in self.steps) != list(range(len(ids))):
            raise ValueError("Provide exactly one step for each to-do item.")
        dependencies = []
        bindings = {}
        for step in self.steps:
            if step.handler not in BUILTIN_TASK_HANDLERS:
                raise ValueError("Choose a registered workflow handler.")
            if any(index < 0 or index >= len(ids) for index in step.depends_on):
                raise ValueError("A dependency references an unknown to-do index.")
            if step.handler == "normalize_text" and not (step.text or "").strip():
                raise ValueError("normalize_text requires source text.")
            if step.handler != "normalize_text" and not step.depends_on:
                raise ValueError("This handler requires at least one predecessor.")
            task_id = ids[step.todo_index]
            dependencies.extend(
                WorkflowDependency(from_task_id=ids[index], to_task_id=task_id) for index in step.depends_on
            )
            bindings[task_id] = TaskStep(handler=step.handler, inputs={"text": step.text} if step.text is not None else {})
        plan = plan.revise(tasks, WorkflowPlanUpdate(
            expected_plan_revision=plan.plan_revision, dependencies=tuple(dependencies),
        ))
        return WorkflowExecution(plan=plan, tasks=tasks, steps=bindings)


@tool(response_format="content_and_artifact")
def propose_workflow(steps: list[ProposedStep], runtime: ToolRuntime) -> tuple[str, dict | None]:
    """Request human approval for the current to-do list. Use a separate call after write_todos.

    Supply one step per item. Available handlers are normalize_text (requires text),
    count_words, uppercase and llm_review (consume predecessor text, llm_review asks the model for an edit), and collect (returns predecessor
    outputs keyed by task ID). Do not substitute these handlers for unsupported work.
    """
    titles = [todo["content"] for todo in runtime.state.get("todos") or []]
    todo_dag = runtime.state.get("todo_dag") or []
    if len(todo_dag) == len(titles):
        index_by_id = {entry["id"]: idx for idx, entry in enumerate(todo_dag) if entry.get("id")}
        steps = [
            step.model_copy(
                update={
                    "depends_on": [
                        index_by_id[dep]
                        for dep in todo_dag[step.todo_index].get("depends_on", [])
                        if dep in index_by_id
                    ]
                }
            )
            if not step.depends_on and 0 <= step.todo_index < len(todo_dag) and todo_dag[step.todo_index].get("depends_on")
            else step
            for step in steps
        ]
    try:
        proposal = WorkflowProposal(titles=titles, steps=steps)
        proposal.bind(
            [WorkflowTask(task_id=uuid4(), content=title, status="pending") for title in titles],
            WorkflowPlan(),
        )
    except ValueError as exc:
        return f"Workflow proposal invalid: {exc}", None
    return "Workflow proposal ready for human approval.", proposal.model_dump(mode="json")
