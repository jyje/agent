"""Agent-independent task identities and versioned dependency graphs."""

from collections import Counter, defaultdict, deque
from typing import Literal, Sequence
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class TaskProgress(BaseModel):
    content: str
    status: Literal["pending", "in_progress", "completed", "failed"]


class WorkflowTask(TaskProgress):
    task_id: UUID


class WorkflowDependency(BaseModel):
    from_task_id: UUID
    to_task_id: UUID


class WorkflowPlanUpdate(BaseModel):
    expected_plan_revision: int = Field(ge=0)
    dependencies: tuple[WorkflowDependency, ...] = ()


class StaleWorkflowPlan(ValueError):
    pass


class WorkflowPlan(BaseModel):
    plan_revision: int = Field(default=0, ge=0)
    task_ids: tuple[UUID, ...] = ()
    dependencies: tuple[WorkflowDependency, ...] = ()

    def revise(
        self, tasks: Sequence[WorkflowTask], update: WorkflowPlanUpdate | None = None
    ) -> "WorkflowPlan":
        task_ids = tuple(sorted(task.task_id for task in tasks))
        if len(task_ids) != len(set(task_ids)):
            raise ValueError("Task IDs must be unique.")
        if update is not None and update.expected_plan_revision != self.plan_revision:
            raise StaleWorkflowPlan("The workflow plan revision has changed.")
        task_set = set(task_ids)
        dependencies = update.dependencies if update is not None else tuple(
            edge for edge in self.dependencies
            if edge.from_task_id in task_set and edge.to_task_id in task_set
        )
        connections = sorted((edge.from_task_id, edge.to_task_id) for edge in dependencies)
        if len(connections) != len(set(connections)):
            raise ValueError("Dependencies must be unique.")
        outgoing = defaultdict(list)
        incoming = dict.fromkeys(task_ids, 0)
        for source, target in connections:
            if source not in task_set or target not in task_set:
                raise ValueError("A dependency references an unknown task ID.")
            if source == target:
                raise ValueError("A task cannot depend on itself.")
            outgoing[source].append(target)
            incoming[target] += 1
        ready = deque(task for task, degree in incoming.items() if degree == 0)
        visited = 0
        while ready:
            visited += 1
            for target in outgoing[ready.popleft()]:
                incoming[target] -= 1
                if incoming[target] == 0:
                    ready.append(target)
        if visited != len(task_ids):
            raise ValueError("Workflow dependencies contain a cycle.")
        canonical = tuple(WorkflowDependency(from_task_id=source, to_task_id=target)
                          for source, target in connections)
        if task_ids == self.task_ids and canonical == self.dependencies:
            return self
        return WorkflowPlan(plan_revision=self.plan_revision + 1, task_ids=task_ids, dependencies=canonical)


def reconcile_task_progress(
    previous: Sequence[WorkflowTask], progress: Sequence[TaskProgress],
) -> list[WorkflowTask]:
    """Adapt lists without IDs. Carry IDs forward only for unambiguous matches."""
    old_counts = Counter(task.content for task in previous)
    new_counts = Counter(task.content for task in progress)
    previous_ids = {task.content: task.task_id for task in previous if old_counts[task.content] == 1}
    return [
        WorkflowTask(task_id=previous_ids.get(task.content) or uuid4(), **task.model_dump())
        if new_counts[task.content] == 1
        else WorkflowTask(task_id=uuid4(), **task.model_dump())
        for task in progress
    ]
