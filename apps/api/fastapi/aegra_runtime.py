"""Remote Agent Protocol (Aegra) runtime using RemoteGraph + langgraph_sdk with full parity."""

from __future__ import annotations

import asyncio
import os
import time
from typing import TYPE_CHECKING, Any
from uuid import uuid5

import httpx
from agent_workbench_core import (
    DISCOVERY_DEPTH_HEADER,
    MAX_DISCOVERY_DEPTH,
    SURFACES_KEY,
    ProviderSettings,
)
from agent_workbench_core.workflow_execution import WORKFLOW_RECURSION_LIMIT
from langgraph.pregel.remote import RemoteGraph
from langgraph_sdk import get_client
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from apps.api.fastapi.auth import is_test_owner
from apps.api.fastapi.execution_runtime import (
    ExecutionMode,
    StreamTracker,
    apply_chat_message_delta,
    apply_chat_updates,
    build_run_metrics,
)
from apps.api.fastapi.run_state import WorkbenchTodo, todo_dag_changes

if TYPE_CHECKING:
    from apps.api.fastapi.main import Run
    from apps.api.fastapi.run_state import PostgresRuns


class RetryRun(Exception):
    pass


class AegraRuntime:
    """RemoteGraphRuntime backed by an external Agent Protocol / Aegra server.

    - Uses ``RemoteGraph(..., distributed_tracing=True)`` for state reads/writes
      and OTel trace context propagation.
    - Uses ``langgraph_sdk`` client for resumable run creation, ``join_stream``,
      cancellation, and optional shared-DB recovery.
    - Supports full provider lists by passing only ``{provider, model, effort}``
      inside ``config['configurable']`` (never raw API keys).
    """

    mode: ExecutionMode = "remote"

    def __init__(self, url: str, *, api_key: str | None = None):
        self.url = url.rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("AEGRA_API_KEY")
        self.client = get_client(url=self.url, api_key=self.api_key)

    def remote_graph(
        self, graph_id: str, *, headers: dict[str, str] | None = None
    ) -> RemoteGraph:
        return RemoteGraph(
            graph_id,
            url=self.url,
            api_key=self.api_key,
            headers=headers or None,
            client=self.client,
            distributed_tracing=True,
        )

    @staticmethod
    def _model_configurable(run: "Run") -> dict[str, Any]:
        cfg: dict[str, Any] = {}
        if run.snapshot.provider and run.snapshot.provider != "server":
            cfg["provider"] = run.snapshot.provider
        if run.snapshot.model_label and run.snapshot.model_label != "FakeLLM":
            cfg["model"] = run.snapshot.model_label
        elif run.snapshot.provider == "fake":
            cfg["provider"] = "fake"
        if run.snapshot.effort:
            cfg["effort"] = run.snapshot.effort
        if run.snapshot.surfaces:
            cfg[SURFACES_KEY] = True
        return cfg

    async def execute(
        self,
        run: "Run",
        payload: Any,
        approved: bool | None,
        store: "PostgresRuns | None",
        *,
        schedule_auto_title: Any = None,
    ):
        try:
            await self.follow(
                run,
                payload,
                approved,
                store if run.operation_id else None,
                schedule_auto_title=schedule_auto_title,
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
        self,
        run: "Run",
        payload: Any,
        approved: bool | None,
        store: "PostgresRuns | None",
        *,
        schedule_auto_title: Any = None,
    ):
        tracker = StreamTracker(started=time.perf_counter())
        thread_id = self.remote_thread_id(run)
        kind = run.snapshot.kind
        planned = run.snapshot.workflow_execution is not None
        resume = approved is not None and not planned
        graph_id = "planned_workflow" if planned else kind

        configurable = self._model_configurable(run)
        # The broker executes in another process. Carry only the current span
        # identity through the durable config, never baggage or credentials.
        if os.getenv("AGENT_FORWARD_TRACE_CONTEXT") == "1" and not is_test_owner(run.owner):
            carrier: dict[str, str] = {}
            TraceContextTextMapPropagator().inject(carrier)
            if parent := carrier.get("traceparent"):
                configurable["workbench_traceparent"] = parent
                configurable["workbench_session_id"] = str(run.snapshot.thread_id)
        if store and run.operation_id:
            configurable["workbench_operation_id"] = str(run.operation_id)
        config: dict[str, Any] = {}
        if planned:
            config["recursion_limit"] = WORKFLOW_RECURSION_LIMIT
        if configurable:
            config["configurable"] = configurable

        modes = (
            ["updates", "custom"]
            if planned or kind == "pipeline"
            else ["updates", "messages-tuple"]
        )
        try:
            if store and hasattr(store, "find_remote") and not run.remote_run_id:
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
                        headers=run.trace_headers or None,
                    )
                    run.remote_run_id = remote["run_id"]
                except httpx.HTTPStatusError:
                    if not store or not hasattr(store, "find_remote"):
                        raise
                    run.remote_run_id = await store.find_remote(run.operation_id)
                    if not run.remote_run_id:
                        raise
                    reattached = True
            if store and hasattr(store, "link_remote"):
                await store.link_remote(run)
        finally:
            run.remote_ready.set()

        if not reattached:
            await self.stream(run, thread_id, kind, tracker)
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

        await self.complete(
            run,
            thread_id,
            kind,
            remote["status"],
            tracker=tracker,
            schedule_auto_title=schedule_auto_title,
        )

    async def stream(
        self, run: "Run", thread_id: str, kind: str, tracker: StreamTracker
    ):
        async for part in self.client.runs.join_stream(
            thread_id, run.remote_run_id, headers=run.trace_headers or None
        ):
            if run.snapshot.workflow_execution is not None:
                if part.event == "custom":
                    await run.plan_event(part.data)
            elif kind == "pipeline":
                await run.workflow_event(part.event, part.data)
            elif part.event == "updates" and kind == "chat":
                await apply_chat_updates(run, part.data)
            elif part.event == "messages" and kind == "chat":
                message = (
                    part.data[0] if isinstance(part.data, list) and part.data else None
                )
                if message is not None:
                    await apply_chat_message_delta(run, message, tracker)

    async def complete(
        self,
        run: "Run",
        thread_id: str,
        kind: str,
        status: str,
        *,
        tracker: StreamTracker | None = None,
        schedule_auto_title: Any = None,
    ):
        active_tracker = tracker or StreamTracker(started=time.perf_counter())
        checkpoint = await self.client.threads.get_state(thread_id)
        values = checkpoint.get("values") or {}
        checkpoint_id = (
            checkpoint.get("checkpoint", {}).get("checkpoint_id")
            or checkpoint.get("checkpoint_id")
            or checkpoint.get("config", {}).get("configurable", {}).get("checkpoint_id")
        )
        if run.snapshot.workflow_execution is not None:
            metrics = build_run_metrics(run, active_tracker)
            await run.finish_plan(values.get("results", {}), metrics=metrics)
            return
        if kind == "pipeline":
            updates: dict[str, dict] = {}
            if "draft" in values:
                updates["draft"] = {"draft": values["draft"]}
            for node, key in (("extract", "findings"), ("validate", "word_count")):
                if key in values:
                    updates[node] = {}
            if "result" in values:
                updates["publish" if values["approved"] else "stop"] = {}
            await run.workflow_event(
                "updates",
                {
                    node: update
                    for node, update in updates.items()
                    if run.snapshot.workflow_nodes.get(node) != "done"
                },
            )
        if status == "interrupted":
            interrupts = [
                interrupt
                for task in checkpoint.get("tasks", [])
                for interrupt in task.get("interrupts", [])
            ]
            if kind != "pipeline" or len(interrupts) != 1:
                raise RuntimeError("Unexpected Aegra approval checkpoint")
            await run.update(
                status="waiting", approval=interrupts[0]["value"], step="review"
            )
        elif kind == "pipeline":
            metrics = build_run_metrics(run, active_tracker)
            await run.update(
                output=values["result"],
                step="review",
                status="completed" if values["approved"] else "rejected",
                metrics=metrics,
                checkpoint_id=checkpoint_id,
            )
            if schedule_auto_title:
                schedule_auto_title(run)
        else:
            if todo_changes := todo_dag_changes(values, run.snapshot):
                await run.update(**todo_changes)
            elif "todos" in values:
                todos = [WorkbenchTodo.model_validate(todo) for todo in values["todos"]]
                if todos != run.snapshot.todos:
                    await run.update(todos=todos)
            messages = values.get("messages") or []
            metrics = build_run_metrics(run, active_tracker, messages=messages)
            await run.complete_chat(
                messages, metrics=metrics, checkpoint_id=checkpoint_id
            )
            if schedule_auto_title:
                schedule_auto_title(run)

    async def get_thread_state(
        self, thread_id: str
    ) -> tuple[str | None, dict[str, Any] | None]:
        try:
            graph = self.remote_graph("chat")
            snapshot = await graph.aget_state({"configurable": {"thread_id": str(thread_id)}})
            cp_id = snapshot.config.get("configurable", {}).get("checkpoint_id")
            values = snapshot.values if isinstance(snapshot.values, dict) else None
            return cp_id, values
        except Exception:
            try:
                checkpoint = await self.client.threads.get_state(str(thread_id))
                cp_id = (
                    checkpoint.get("checkpoint", {}).get("checkpoint_id")
                    or checkpoint.get("checkpoint_id")
                    or checkpoint.get("config", {}).get("configurable", {}).get("checkpoint_id")
                )
                values = checkpoint.get("values")
                return cp_id, values if isinstance(values, dict) else None
            except Exception:
                return None, None

    async def update_thread_state(self, thread_id: str, values: dict[str, Any]) -> None:
        graph = self.remote_graph("chat")
        await graph.aupdate_state({"configurable": {"thread_id": str(thread_id)}}, values)

    async def fork_thread(
        self,
        source_thread_id: str,
        target_thread_id: str,
        *,
        up_to_checkpoint_id: str | None = None,
    ) -> str | None:
        try:
            cfg: dict[str, Any] = {"configurable": {"thread_id": str(source_thread_id)}}
            if up_to_checkpoint_id:
                cfg["configurable"]["checkpoint_id"] = up_to_checkpoint_id
            source = await self.client.threads.get_state(
                str(source_thread_id), checkpoint_id=up_to_checkpoint_id
            )
            values = source.get("values") or {}
            await self.client.threads.create(
                thread_id=str(target_thread_id), graph_id="chat", if_exists="do_nothing"
            )
            if values:
                await self.update_thread_state(str(target_thread_id), values)
            target = await self.client.threads.get_state(str(target_thread_id))
            return (
                target.get("checkpoint", {}).get("checkpoint_id")
                or target.get("checkpoint_id")
                or target.get("config", {}).get("configurable", {}).get("checkpoint_id")
            )
        except Exception:
            return None

    async def health(self) -> dict[str, object]:
        headers = {"X-Api-Key": self.api_key} if self.api_key else {}
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                response = await client.get(f"{self.url}/health", headers=headers)
                response.raise_for_status()
            return {"mode": "remote", "connected": True, "url": self.url}
        except httpx.HTTPError:
            return {"mode": "remote", "connected": False, "url": self.url}

    async def server_info(self) -> dict[str, object]:
        """Probe remote Aegra /health and /runtime/info to detect server version and graphs."""
        headers = {"X-Api-Key": self.api_key} if self.api_key else {}
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                health_resp = await client.get(f"{self.url}/health", headers=headers)
                health_resp.raise_for_status()
                latency_ms = round((time.perf_counter() - started) * 1000, 1)
                server = "aegra"
                version: str | None = None
                graphs: list[str] = []
                try:
                    info_resp = await client.get(f"{self.url}/runtime/info", headers=headers)
                    if info_resp.status_code == 200:
                        payload = info_resp.json()
                        if isinstance(payload, dict):
                            if isinstance(payload.get("server"), str):
                                server = payload["server"]
                            if isinstance(payload.get("version"), str):
                                version = payload["version"]
                            raw_graphs = payload.get("graphs")
                            if isinstance(raw_graphs, list):
                                graphs = [str(g) for g in raw_graphs]
                except (httpx.HTTPError, ValueError):
                    pass
                return {
                    "mode": "remote",
                    "connected": True,
                    "url": self.url,
                    "server": server,
                    "version": version,
                    "graphs": graphs,
                    "latency_ms": latency_ms,
                }
        except httpx.HTTPError as exc:
            return {
                "mode": "remote",
                "connected": False,
                "url": self.url,
                "server": "aegra",
                "version": None,
                "graphs": [],
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                "error": str(exc),
            }

    async def remote_catalog(
        self, *, depth: int = 0, settings: dict[str, ProviderSettings] | None = None
    ) -> dict[str, object]:
        """Fetch the remote Aegra server's provider catalog with depth-1 recursion cap."""
        if depth >= MAX_DISCOVERY_DEPTH:
            return {
                "providers": [],
                "depth": depth,
                "max_depth": MAX_DISCOVERY_DEPTH,
                "truncated": True,
            }
        headers = {DISCOVERY_DEPTH_HEADER: str(depth + 1)}
        if self.api_key:
            headers["X-Api-Key"] = self.api_key
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                url = f"{self.url}/providers/catalog"
                response = None
                if settings:
                    body = {"settings": {key: value.model_dump() for key, value in settings.items()}}
                    response = await client.post(url, headers=headers, json=body)
                # Older servers know only GET, which lists their initial values.
                if response is None or response.status_code in {404, 405}:
                    response = await client.get(url, headers=headers)
                response.raise_for_status()
                payload = response.json()
                return payload if isinstance(payload, dict) else {"providers": [], "truncated": True}
        except (httpx.HTTPError, ValueError):
            return {
                "providers": [],
                "depth": depth + 1,
                "max_depth": MAX_DISCOVERY_DEPTH,
                "truncated": True,
            }

    @staticmethod
    def remote_thread_id(run: "Run") -> str:
        snapshot = run.snapshot
        if snapshot.kind == "chat" and snapshot.workflow_execution is not None:
            return str(uuid5(snapshot.id, "planned-workflow"))
        return str(snapshot.thread_id)

    async def cancel(self, run: "Run") -> bool:
        """Re-signal after worker loss until Aegra confirms an interruption."""
        await run.remote_ready.wait()
        if not run.remote_run_id:
            return True
        thread_id = self.remote_thread_id(run)
        # A signal to a dead lease holder is lost. Aegra can reconcile an
        # expired lease or signal its new owner on the next cancel request.
        for _ in range(24):
            await self.client.runs.cancel(thread_id, run.remote_run_id, wait=False)
            await asyncio.sleep(0.4)
            remote = await self.client.runs.get(thread_id, run.remote_run_id)
            if remote["status"] not in {"pending", "running"}:
                return remote["status"] == "interrupted"
        raise RetryRun
