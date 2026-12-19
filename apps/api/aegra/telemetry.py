"""Restore the API parent inside the Aegra worker after the Redis handoff."""

import os
from contextlib import contextmanager
from functools import lru_cache

from langchain.agents.middleware import AgentMiddleware
from langgraph.config import get_config
from opentelemetry.context import Context
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator


@lru_cache(maxsize=1)
def worker_tracer():
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    # Aegra creates a separate global trace per worker job. Keep this bridge
    # isolated so instrumentation of unrelated Agent Protocol requests is unchanged.
    resource = Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME", "agent-aegra")}
    )
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    return provider.get_tracer("agent.worker")


@contextmanager
def worker_span(name: str):
    config = get_config().get("configurable", {})
    parent = config.get("workbench_traceparent")
    if not parent or not os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
        yield
        return
    context = TraceContextTextMapPropagator().extract(
        {"traceparent": parent}, context=Context()
    )
    attributes = {
        "session.id": str(config.get("workbench_session_id", "")),
        "agent.operation.id": str(config.get("workbench_operation_id", "")),
    }
    with worker_tracer().start_as_current_span(
        name,
        context=context,
        attributes=attributes,
        record_exception=False,
    ):
        yield


class WorkerTracing(AgentMiddleware):
    async def awrap_model_call(self, request, handler):
        with worker_span("aegra.chat"):
            return await handler(request)

    async def awrap_tool_call(self, request, handler):
        with worker_span("aegra.tool"):
            return await handler(request)


def traced_task(handler, name: str):
    async def execute(task):
        with worker_span(f"aegra.task.{name}"):
            return await handler(task)

    return execute
