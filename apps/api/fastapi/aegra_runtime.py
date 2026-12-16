"""Translate Aegra run events and checkpoints to product snapshots."""

import asyncio
import os
from typing import TYPE_CHECKING
from uuid import uuid5

import httpx
from langchain_core.messages import AIMessage
from langgraph_sdk import get_client

from agent_workbench_core.workflow_execution import WORKFLOW_RECURSION_LIMIT

from apps.api.fastapi.run_state import WorkbenchTodo, todo_dag_changes, updated_todos

if TYPE_CHECKING:
    from apps.api.fastapi.main import Run
    from apps.api.fastapi.run_state import PostgresRuns


class RetryRun(Exception):
    pass


class AegraRuntime:
    def __init__(self, url: str):
        self.client = get_client(url=url, api_key=os.getenv("AEGRA_API_KEY"))

    async def execute(
        self, run: "Run", payload, approved: bool | None, store: "PostgresRuns | None"
    ):
        try:
            await self.follow(
                run, payload, approved, store if run.operation_id else None
            )
        except httpx.TransportError as exc:
            if not run.operation_id:
                raise
            raise RetryRun from exc
        except httpx.HTTPStatusError as exc:
            if not run.operation_id or exc.response.status_code < 500:
                raise
            raise RetryRun from exc

    async def follow(
        self, run: "Run", payload, approved: bool | None, store: "PostgresRuns | None"
    ):
        thread_id = self.remote_thread_id(run)
        kind = run.snapshot.kind
        planned = run.snapshot.workflow_execution is not None
        resume = approved is not None and not planned
        graph_id = "planned_workflow" if planned else kind
        config = {}
        if planned:
            config["recursion_limit"] = WORKFLOW_RECURSION_LIMIT
        if store:
            config["configurable"] = {"workbench_operation_id": str(run.operation_id)}
        modes = ["updates", "custom"] if planned or kind == "pipeline" else ["updates", "messages-tuple"]
        try:
            if store and not run.remote_run_id:
                run.remote_run_id = await store.find_remote(run.operation_id)
            reattached = bool(run.remote_run_id)
            if not reattached:
                if not resume and (planned or run.snapshot.id == run.snapshot.thread_id):
                    await self.client.threads.create(
                        thread_id=thread_id, graph_id=graph_id, if_exists="do_nothing"
                    )
                try:
                    remote = await self.client.runs.create(
                        thread_id,
                        graph_id,
                        input=None if resume else payload,
                        command={"resume": approved} if resume else None,
                        stream_mode=modes,
                        stream_resumable=True,
                        multitask_strategy="reject",
                        metadata={"workbench_run_id": str(run.snapshot.id)},
                        config=config or None,
                    )
                    run.remote_run_id = remote["run_id"]
                except httpx.HTTPStatusError:
                    if not store:
                        raise
                    run.remote_run_id = await store.find_remote(run.operation_id)
                    if not run.remote_run_id:
                        raise
                    reattached = True
            if store:
                await store.link_remote(run)
        finally:
            run.remote_ready.set()

        if not reattached:
            await self.stream(run, thread_id, kind)
        while True:
            remote = await self.client.runs.get(thread_id, run.remote_run_id)
            if run.remote_cancellation is not None:
                await run.remote_cancellation.wait()
                continue
            if remote["status"] not in {"pending", "running"}:
                break
            await asyncio.sleep(0.25)
        if remote["status"] not in {"success", "interrupted"}:
            raise RuntimeError(f"Aegra run ended with status {remote['status']}")

        await self.complete(run, thread_id, kind, remote["status"])

    async def stream(self, run: "Run", thread_id: str, kind: str):
        async for part in self.client.runs.join_stream(thread_id, run.remote_run_id):
            if run.snapshot.workflow_execution is not None:
                if part.event == "custom":
                    await run.plan_event(part.data)
            elif kind == "pipeline":
                await run.workflow_event(part.event, part.data)
            elif part.event == "updates" and kind == "chat":
                if todo_changes := todo_dag_changes(part.data, run.snapshot):
                    await run.update(**todo_changes)
            elif part.event == "messages" and kind == "chat":
                message = (
                    part.data[0] if isinstance(part.data, list) and part.data else None
                )
                if isinstance(message, dict) and message.get("type") in {
                    "ai",
                    "AIMessageChunk",
                }:
                    if text := AIMessage(content=message.get("content", "")).text:
                        await run.update(output=run.snapshot.output + text)

    async def complete(self, run: "Run", thread_id: str, kind: str, status: str):
        checkpoint = await self.client.threads.get_state(thread_id)
        values = checkpoint["values"]
        if run.snapshot.workflow_execution is not None:
            await run.finish_plan(values.get("results", {}))
            return
        if kind == "pipeline":
            updates = {}
            if "draft" in values:
                updates["draft"] = {"draft": values["draft"]}
            for node, key in (("extract", "findings"), ("validate", "word_count")):
                if key in values:
                    updates[node] = {}
            if "result" in values:
                updates["publish" if values["approved"] else "stop"] = {}
            await run.workflow_event("updates", {
                node: update for node, update in updates.items()
                if run.snapshot.workflow_nodes.get(node) != "done"
            })
        if status == "interrupted":
            interrupts = [
                interrupt
                for task in checkpoint["tasks"]
                for interrupt in task.get("interrupts", [])
            ]
            if kind != "pipeline" or len(interrupts) != 1:
                raise RuntimeError("Unexpected Aegra approval checkpoint")
            await run.update(
                status="waiting", approval=interrupts[0]["value"], step="review"
            )
        elif kind == "pipeline":
            await run.update(
                output=values["result"],
                step="review",
                status="completed" if values["approved"] else "rejected",
            )
        else:
            if todo_changes := todo_dag_changes(values, run.snapshot):
                await run.update(**todo_changes)
            elif "todos" in values:
                todos = [WorkbenchTodo.model_validate(todo) for todo in values["todos"]]
                if todos != run.snapshot.todos:
                    await run.update(todos=todos)
            await run.complete_chat(values["messages"])

    @staticmethod
    def remote_thread_id(run: "Run") -> str:
        snapshot = run.snapshot
        if snapshot.kind == "chat" and snapshot.workflow_execution is not None:
            return str(uuid5(snapshot.id, "planned-workflow"))
        return str(snapshot.thread_id)

    async def cancel(self, run: "Run"):
        await run.remote_ready.wait()
        if run.remote_run_id:
            await self.client.runs.cancel(
                self.remote_thread_id(run), run.remote_run_id, wait=True
            )
