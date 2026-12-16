"""Verify DagTodoMiddleware dependency validation, strict state transitions, and persistence."""

import asyncio
import json

import pytest
from langchain_core.messages import AIMessage

from agent_workbench_core import (
    DagTodoItem,
    FakeLLM,
    FakeRule,
    SqliteCheckpointSaver,
    build_chat_agent,
    normalize_dag_todos,
    stable_task_uuid,
)


def test_normalize_dag_todos_validates_graph_and_strict_predecessors():
    items = [
        DagTodoItem(id="review", content="Review docs", status="in_progress"),
        DagTodoItem(id="draft", content="Draft updates", status="pending", depends_on=["review"]),
        DagTodoItem(id="links", content="Check links", status="pending", depends_on=["review"]),
        DagTodoItem(id="verify", content="Verify all", status="pending", depends_on=["draft", "links"]),
    ]
    dag, flat, ready, blocked = normalize_dag_todos(items)
    assert [entry["id"] for entry in dag] == ["review", "draft", "links", "verify"]
    assert dag[0]["task_id"] == str(stable_task_uuid("review"))
    assert flat[0] == {"content": "Review docs", "status": "in_progress"}
    assert ready == []
    assert blocked == ["draft", "links", "verify"]

    # Strict transition guard: cannot start 'draft' while 'review' is still in_progress
    with pytest.raises(ValueError, match="Cannot set task 'draft' to 'in_progress'"):
        normalize_dag_todos([
            DagTodoItem(id="review", content="Review docs", status="in_progress"),
            DagTodoItem(id="draft", content="Draft updates", status="in_progress", depends_on=["review"]),
        ])

    # Once 'review' is completed, 'draft' can move to in_progress and 'links' becomes ready
    dag2, _, ready2, blocked2 = normalize_dag_todos([
        DagTodoItem(id="review", content="Review docs (renamed)", status="completed"),
        DagTodoItem(id="draft", content="Draft updates", status="in_progress", depends_on=["review"]),
        DagTodoItem(id="links", content="Check links", status="pending", depends_on=["review"]),
        DagTodoItem(id="verify", content="Verify all", status="pending", depends_on=["draft", "links"]),
    ], dag)
    assert dag2[0]["task_id"] == dag[0]["task_id"]
    assert ready2 == ["links"]
    assert blocked2 == ["verify"]

    # Reject cycle, self-dependency, unknown predecessor, duplicate IDs
    with pytest.raises(ValueError, match="cycle"):
        normalize_dag_todos([
            DagTodoItem(id="a", content="A", status="pending", depends_on=["b"]),
            DagTodoItem(id="b", content="B", status="pending", depends_on=["a"]),
        ])
    with pytest.raises(ValueError, match="depend on itself"):
        normalize_dag_todos([DagTodoItem(id="a", content="A", status="pending", depends_on=["a"])])
    with pytest.raises(ValueError, match="unknown task"):
        normalize_dag_todos([DagTodoItem(id="a", content="A", status="pending", depends_on=["missing"])])
    with pytest.raises(ValueError, match="Duplicate task id"):
        normalize_dag_todos([
            DagTodoItem(id="a", content="A", status="pending"),
            DagTodoItem(id="a", content="B", status="pending"),
        ])


def test_dag_todo_middleware_rejects_premature_start_without_corrupting_state(tmp_path):
    db_path = tmp_path / "dag-todos.sqlite3"
    rules = (
        FakeRule(
            r"^start valid$",
            tool="write_todos",
            arguments=json.dumps({
                "todos": [
                    {"id": "step1", "content": "Analyze", "status": "in_progress", "depends_on": []},
                    {"id": "step2", "content": "Build", "status": "pending", "depends_on": ["step1"]},
                ]
            }),
        ),
        FakeRule(
            r"^start invalid$",
            tool="write_todos",
            arguments=json.dumps({
                "todos": [
                    {"id": "step1", "content": "Analyze", "status": "in_progress", "depends_on": []},
                    {"id": "step2", "content": "Build", "status": "in_progress", "depends_on": ["step1"]},
                ]
            }),
        ),
        FakeRule(r"^Updated todo list", "Plan updated.", role="tool"),
        FakeRule(r"^Error updating DAG todo list", "Will finish step1 first.", role="tool"),
    )

    async def verify():
        saver = SqliteCheckpointSaver(db_path)
        try:
            agent = build_chat_agent(FakeLLM(rules=rules), checkpointer=saver)
            cfg = {"configurable": {"thread_id": "dag-guard-1"}}
            await agent.ainvoke({"messages": [{"role": "user", "content": "start valid"}]}, cfg)
            state1 = await agent.aget_state(cfg)
            assert [e["id"] for e in state1.values["todo_dag"]] == ["step1", "step2"]

            # Attempt invalid transition; middleware must return an error ToolMessage and preserve prior todo_dag
            await agent.ainvoke({"messages": [{"role": "user", "content": "start invalid"}]}, cfg)
            state2 = await agent.aget_state(cfg)
            tool_errors = [m for m in state2.values["messages"] if m.type == "tool" and getattr(m, "status", None) == "error"]
            assert tool_errors and "step1" in tool_errors[-1].content
            assert state2.values["todo_dag"] == state1.values["todo_dag"]
            assert isinstance(state2.values["messages"][-1], AIMessage)
            assert "finish step1 first" in state2.values["messages"][-1].text
        finally:
            saver.close()

    asyncio.run(verify())
