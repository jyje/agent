"""Opt-in OTLP/HTTP export for application spans."""

import os
from collections import deque
from threading import Lock

import httpx
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.resources import Resource
from contextlib import asynccontextmanager
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

from opentelemetry import trace


class ToolSpans(BaseCallbackHandler):
    """Record actual LangChain tool execution without arguments or results."""

    run_inline = True

    def __init__(self, tracer: trace.Tracer, model=None, provider=None):
        self.model = model
        self.provider = provider
        self.tracer = tracer
        self.active: dict[UUID, trace.Span] = {}

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        # A tracing gateway emits its own generation under our forwarded context.
        if not self.provider and os.getenv("AGENT_FORWARD_TRACE_CONTEXT") == "1":
            return
        params = kwargs.get("invocation_params", {})
        name = self.model or params.get("model") or params.get("model_name") or params.get("_type") or "chat"
        self.active[run_id] = self.tracer.start_span(
            "model.generate", attributes={"langfuse.observation.type": "generation",
            "gen_ai.operation.name": "chat", "gen_ai.provider.name": self.provider or os.getenv("LLM_PROVIDER", "server"),
            "gen_ai.request.model": str(name), "langfuse.observation.model.name": str(name)},
        )

    def on_llm_end(self, response, *, run_id, **kwargs):
        span = self.active.get(run_id)
        if span and response.generations and response.generations[0]:
            message = getattr(response.generations[0][-1], "message", None)
            usage = getattr(message, "usage_metadata", None) or {}
            for key in ("input_tokens", "output_tokens"):
                if key in usage:
                    span.set_attribute("gen_ai.usage." + key, usage[key])
            span.set_attribute("agent.output.characters", len(getattr(message, "text", "")))
            calls = getattr(message, "tool_calls", [])
            if calls:
                span.set_attribute("agent.requested.tools", [call["name"] for call in calls])
        self._end(run_id)

    def wrap_handler(self, name, handler):
        async def traced(task):
            # Set the parent in the actual task coroutine, before the model callback.
            with self.tracer.start_as_current_span(
                "task." + name, record_exception=False,
                attributes={"agent.task.id": str(task.task_id), "langfuse.observation.type": "span"},
            ):
                return await handler(task)
        return traced

    def on_llm_error(self, error, *, run_id, **kwargs):
        self._end(run_id, type(error).__name__)

    def on_tool_start(self, serialized, input_str, *, run_id, **kwargs):
        name = kwargs.get("name") or (serialized or {}).get("name") or "unknown"
        self.active[run_id] = self.tracer.start_span(
            f"tool.{name}",
            attributes={"agent.tool.name": name, "langfuse.observation.type": "tool"},
        )

    def on_tool_end(self, output, *, run_id, **kwargs):
        self._end(run_id)

    def on_tool_error(self, error, *, run_id, **kwargs):
        self._end(run_id, type(error).__name__)

    def _end(self, run_id: UUID, error_type: str | None = None):
        if (span := self.active.pop(run_id, None)) is not None:
            if error_type:
                span.set_status(trace.StatusCode.ERROR)
                span.set_attribute("error.type", error_type)
            span.end()

    def close(self):
        for run_id in tuple(self.active):
            self._end(run_id, "incomplete")


class RecentSpans(SpanProcessor):
    """Bounded, redacted local view of the same SDK spans exported via OTLP."""

    def __init__(self):
        self.rows = deque(maxlen=8192)
        self.lock = Lock()

    def on_start(self, span, parent_context=None):
        # Langfuse v4 indexes each observation independently.
        parent = trace.get_current_span(parent_context)
        attrs = getattr(parent, "attributes", None) or {}
        for attr in ("session.id", "agent.run.id"):
            if attr in attrs and attr not in span.attributes:
                span.set_attribute(attr, attrs[attr])

    def on_end(self, span):
        row = {
            "name": span.name, "id": trace.format_span_id(span.context.span_id),
            "parent": trace.format_span_id(span.parent.span_id) if span.parent else None,
            "duration_ms": round((span.end_time - span.start_time) / 1e6, 2),
            "failed": span.status.status_code == trace.StatusCode.ERROR,
        }
        attrs = span.attributes
        if span.name == "model.generate":
            row["inference"] = {
                "provider": attrs.get("gen_ai.provider.name"), "model": attrs.get("gen_ai.request.model"),
                "input_tokens": attrs.get("gen_ai.usage.input_tokens"),
                "output_tokens": attrs.get("gen_ai.usage.output_tokens"),
                "characters": attrs.get("agent.output.characters"),
                "tools": attrs.get("agent.requested.tools", ()),
            }
        with self.lock:
            self.rows.append((trace.format_trace_id(span.context.trace_id), span.attributes.get("agent.run.id"), span.start_time, row))

    def read(self, trace_id, run_id):
        with self.lock:
            rows = [(t, row) for tid, rid, t, row in self.rows if tid == trace_id and rid == run_id]
        return [row for _, row in sorted(rows, key=lambda item: item[0])]


recent = RecentSpans()


async def send_score(snapshot, value):
    base = os.getenv("LANGFUSE_BASE_URL", "").rstrip("/")
    public, secret = os.getenv("LANGFUSE_PUBLIC_KEY"), os.getenv("LANGFUSE_SECRET_KEY")
    if not (base and public and secret and snapshot.trace_id):
        return "local"
    try:
        async with httpx.AsyncClient(auth=(public, secret), timeout=6) as client:
            response = await client.post(base + "/api/public/scores", json={
                "id": str(snapshot.id), "name": "user-feedback", "traceId": snapshot.trace_id,
                "value": value, "dataType": "BOOLEAN",
            })
            response.raise_for_status()
        return "sent"
    except httpx.HTTPError:
        return "retry"


@asynccontextmanager
async def tracing_lifespan(app):
    provider = TracerProvider(resource=Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME", "agent-workbench-api")}
    ))
    provider.add_span_processor(recent)
    if os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    app.state.tracer = provider.get_tracer("agent-workbench")
    try:
        yield
    finally:
        provider.shutdown()
