import asyncio
from uuid import UUID

import pytest

from agent_workbench_core.workflow_execution import (
    TaskContext,
    TaskStep,
    WorkflowExecution,
    build_workflow_executor,
)
from agent_workbench_core.workflow_plan import (
    WorkflowDependency,
    WorkflowPlan,
    WorkflowPlanUpdate,
    WorkflowTask,
)


@pytest.mark.parametrize("fail_branch", [False, True])
def test_execution_fans_out_and_joins_after_all_dependencies(fail_branch):
    async def exercise():
        root, left, right, join = (UUID(int=value) for value in range(1, 5))
        tasks = [
            WorkflowTask(task_id=task_id, content=str(task_id), status="pending")
            for task_id in (root, left, right, join)
        ]
        plan = WorkflowPlan().revise(tasks, WorkflowPlanUpdate(
            expected_plan_revision=0,
            dependencies=tuple(
                WorkflowDependency(from_task_id=source, to_task_id=target)
                for source, target in ((root, left), (root, right), (left, join), (right, join))
            ),
        ))
        spec = WorkflowExecution(plan=plan, tasks=tasks, steps={
            root: TaskStep(handler="root"),
            left: TaskStep(handler="branch"),
            right: TaskStep(handler="branch"),
            join: TaskStep(handler="join"),
        })
        started = set()
        finished = set()
        both_branches_started = asyncio.Event()

        async def prepare(_: TaskContext):
            return "input"

        async def branch(task: TaskContext):
            assert task.upstream == {str(root): "input"}
            started.add(task.task_id)
            if started == {left, right}:
                both_branches_started.set()
            await asyncio.wait_for(both_branches_started.wait(), timeout=2)
            if fail_branch and task.task_id == left:
                raise ValueError("intentional failure")
            finished.add(task.task_id)
            return str(task.task_id)

        async def combine(task: TaskContext):
            assert finished == {left, right}
            return task.upstream

        graph = build_workflow_executor({"root": prepare, "branch": branch, "join": combine}).compile()
        result = await graph.ainvoke({"execution": spec.model_dump(mode="json")})
        assert started == {left, right}
        assert result["results"][str(right)]["status"] == "completed"
        if fail_branch:
            assert result["results"][str(left)]["status"] == "failed"
            assert str(join) not in result["results"]
        else:
            assert result["results"][str(join)] == {
                "status": "completed", "output": {str(left): str(left), str(right): str(right)},
            }

    asyncio.run(exercise())
