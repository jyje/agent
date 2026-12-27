"""Opt-in OTLP/HTTP export and durable local observation view for application spans."""

from __future__ import annotations

import json
import os
from collections import deque
from contextlib import asynccontextmanager
from threading import Lock
from typing import Protocol
from uuid import UUID

import httpx
from langchain_core.callbacks import BaseCallbackHandler
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

# Spans with this attribute stay in the local view and are never exported.
LOCAL_ONLY = "agent.local_only"


class SpanSink(Protocol):
    def record_span(
        self, trace_id: str, run_id: str | None, start_ns: int, row: dict
    ) -> None: ...


_ROLE_MAP = {
    "human": "user",
    "user": "user",
    "ai": "assistant",
    "assistant": "assistant",
    "tool": "tool",
    "system": "system",
    "developer": "system",
}


def _safe_json(value: object) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return json.dumps(str(value), ensure_ascii=False)


def _otel_tool_call(call: dict) -> dict:
    if isinstance(call.get("function"), dict):
        fn = call["function"]
        args = fn.get("arguments", "{}")
        return {
            "id": call.get("id"),
            "type": call.get("type") or "function",
            "function": {
                "name": fn.get("name") or "",
                "arguments": args if isinstance(args, str) else _safe_json(args),
            },
        }
    args = call.get("args", {})
    return {
        "id": call.get("id"),
        "type": "function",
        "function": {
            "name": call.get("name") or "",
            "arguments": args if isinstance(args, str) else _safe_json(args),
        },
    }


def _otel_message(msg: object) -> dict:
    if isinstance(msg, dict):
        role = _ROLE_MAP.get(str(msg.get("role") or msg.get("type") or "unknown").lower(), "unknown")
        out: dict = {"role": role, "content": msg.get("content", "")}
        if msg.get("reasoning"):
            out["reasoning"] = msg["reasoning"]
        if msg.get("name"):
            out["name"] = msg["name"]
        if msg.get("tool_call_id"):
            out["tool_call_id"] = msg["tool_call_id"]
        if msg.get("tool_calls"):
            out["tool_calls"] = [_otel_tool_call(c) for c in msg["tool_calls"] if isinstance(c, dict)]
        return out
    raw_role = getattr(msg, "type", None) or getattr(msg, "role", None) or "unknown"
    role = _ROLE_MAP.get(str(raw_role).lower(), str(raw_role).lower())
    out = {"role": role, "content": getattr(msg, "content", "")}
    add = getattr(msg, "additional_kwargs", None) or {}
    if isinstance(add, dict) and add.get("reasoning_content"):
        out["reasoning"] = add["reasoning_content"]
    if getattr(msg, "name", None):
        out["name"] = getattr(msg, "name")
    if getattr(msg, "tool_call_id", None):
        out["tool_call_id"] = getattr(msg, "tool_call_id")
    calls = getattr(msg, "tool_calls", None)
    if isinstance(calls, list) and calls:
        out["tool_calls"] = [_otel_tool_call(c) for c in calls if isinstance(c, dict)]
    return out


class ToolSpans(BaseCallbackHandler):
    """Record LangChain model and tool spans with OTel GenAI & Langfuse attributes."""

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
        name = (
            self.model
            or params.get("model")
            or params.get("model_name")
            or params.get("_type")
            or "chat"
        )
        attrs: dict[str, object] = {
            "langfuse.observation.type": "generation",
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": self.provider or os.getenv("LLM_PROVIDER", "server"),
            "gen_ai.request.model": str(name),
            "langfuse.observation.model.name": str(name),
        }
        flat_messages = [
            _otel_message(msg)
            for batch in (messages or ())
            for msg in (batch if isinstance(batch, list) else [batch])
        ]
        if flat_messages:
            encoded_input = _safe_json(flat_messages)
            attrs["langfuse.observation.input"] = encoded_input
            attrs["gen_ai.input.messages"] = encoded_input
        tools = params.get("tools") or params.get("functions")
        if isinstance(tools, list) and tools:
            attrs["gen_ai.tool.definitions"] = _safe_json(tools)
        self.active[run_id] = self.tracer.start_span("model.generate", attributes=attrs)

    def on_llm_end(self, response, *, run_id, **kwargs):
        span = self.active.get(run_id)
        if span and response.generations and response.generations[0]:
            message = getattr(response.generations[0][-1], "message", None)
            usage = getattr(message, "usage_metadata", None) or {}
            in_tok = usage.get("input_tokens")
            out_tok = usage.get("output_tokens")
            if in_tok is not None:
                span.set_attribute("gen_ai.usage.input_tokens", int(in_tok))
            if out_tok is not None:
                span.set_attribute("gen_ai.usage.output_tokens", int(out_tok))
            if in_tok is not None or out_tok is not None:
                total = usage.get("total_tokens")
                span.set_attribute(
                    "gen_ai.usage.total_tokens",
                    int(total) if total is not None else int(in_tok or 0) + int(out_tok or 0),
                )
            span.set_attribute("agent.output.characters", len(getattr(message, "text", "")))
            calls = getattr(message, "tool_calls", [])
            if calls:
                span.set_attribute("agent.requested.tools", [call["name"] for call in calls])
            if message is not None:
                encoded_output = _safe_json([_otel_message(message)])
                span.set_attribute("langfuse.observation.output", encoded_output)
                span.set_attribute("gen_ai.output.messages", encoded_output)
        self._end(run_id)

    def wrap_handler(self, name, handler):
        async def traced(task):
            # Set the parent in the actual task coroutine, before the model callback.
            with self.tracer.start_as_current_span(
                "task." + name,
                record_exception=False,
                attributes={
                    "agent.task.id": str(task.task_id),
                    "langfuse.observation.type": "span",
                },
            ):
                return await handler(task)

        return traced

    def on_llm_error(self, error, *, run_id, **kwargs):
        self._end(run_id, type(error).__name__)

    def on_tool_start(self, serialized, input_str, *, run_id, **kwargs):
        name = kwargs.get("name") or (serialized or {}).get("name") or "unknown"
        raw_input = kwargs.get("inputs") if kwargs.get("inputs") is not None else input_str
        encoded_input = _safe_json(raw_input)
        self.active[run_id] = self.tracer.start_span(
            f"tool.{name}",
            attributes={
                "agent.tool.name": name,
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": name,
                "gen_ai.tool.call.arguments": encoded_input,
                "langfuse.observation.type": "tool",
                "langfuse.observation.input": encoded_input,
            },
        )

    def on_tool_end(self, output, *, run_id, **kwargs):
        span = self.active.get(run_id)
        if span is not None:
            call_id = getattr(output, "tool_call_id", None)
            if call_id:
                span.set_attribute("gen_ai.tool.call.id", str(call_id))
            raw_output = getattr(output, "content", output)
            encoded_output = _safe_json(raw_output)
            span.set_attribute("gen_ai.tool.call.result", encoded_output)
            span.set_attribute("langfuse.observation.output", encoded_output)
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
        self.sink: SpanSink | None = None

    def set_sink(self, sink: SpanSink | None) -> None:
        with self.lock:
            self.sink = sink

    def clear(self) -> None:
        with self.lock:
            self.rows.clear()

    def on_start(self, span, parent_context=None):
        # Langfuse v4 indexes each observation independently.
        parent = trace.get_current_span(parent_context)
        attrs = getattr(parent, "attributes", None) or {}
        for attr in ("session.id", "langfuse.session.id", "agent.run.id", LOCAL_ONLY):
            if attr in attrs and attr not in span.attributes:
                span.set_attribute(attr, attrs[attr])
        if "session.id" in span.attributes and "langfuse.session.id" not in span.attributes:
            span.set_attribute("langfuse.session.id", span.attributes["session.id"])

    def on_end(self, span):
        row = {
            "name": span.name,
            "id": trace.format_span_id(span.context.span_id),
            "parent": trace.format_span_id(span.parent.span_id) if span.parent else None,
            "duration_ms": round((span.end_time - span.start_time) / 1e6, 2),
            "failed": span.status.status_code == trace.StatusCode.ERROR,
        }
        attrs = span.attributes
        if span.name == "model.generate":
            row["inference"] = {
                "provider": attrs.get("gen_ai.provider.name"),
                "model": attrs.get("gen_ai.request.model"),
                "input_tokens": attrs.get("gen_ai.usage.input_tokens"),
                "output_tokens": attrs.get("gen_ai.usage.output_tokens"),
                "characters": attrs.get("agent.output.characters"),
                "tools": list(attrs.get("agent.requested.tools", ())),
            }
        trace_id = trace.format_trace_id(span.context.trace_id)
        run_id = span.attributes.get("agent.run.id")
        with self.lock:
            self.rows.append((trace_id, run_id, span.start_time, row))
            sink = self.sink
        if sink is not None:
            sink.record_span(trace_id, str(run_id) if run_id else None, int(span.start_time), row)

    def read_runs(self, run_ids: set[str]) -> list[tuple[str, int, dict]]:
        with self.lock:
            return [(str(rid), t, row) for _, rid, t, row in self.rows if str(rid) in run_ids]

    def read(self, trace_id: str | None, run_id: str) -> list[dict]:
        with self.lock:
            rows = [
                (t, row)
                for tid, rid, t, row in self.rows
                if tid == trace_id and rid == run_id
            ]
        return [row for _, row in sorted(rows, key=lambda item: item[0])]


class SharedSpans(BatchSpanProcessor):
    """Export spans, except the ones that belong to a Gallery test run."""

    def on_end(self, span):
        if not (span.attributes or {}).get(LOCAL_ONLY):
            super().on_end(span)


recent = RecentSpans()
_default_provider = TracerProvider(
    resource=Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME", "agent-workbench-api")}
    )
)
_default_provider.add_span_processor(recent)
default_tracer = _default_provider.get_tracer("agent-workbench")


def summarize_usage(spans: list[dict]) -> dict[str, int]:
    calls = 0
    input_tokens = 0
    output_tokens = 0
    characters = 0
    for span in spans:
        inference = span.get("inference")
        if inference:
            calls += 1
            input_tokens += int(inference.get("input_tokens") or 0)
            output_tokens += int(inference.get("output_tokens") or 0)
            characters += int(inference.get("characters") or 0)
    return {
        "calls": calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "characters": characters,
    }


async def send_score(snapshot, value):
    base = os.getenv("LANGFUSE_BASE_URL", "").rstrip("/")
    public, secret = os.getenv("LANGFUSE_PUBLIC_KEY"), os.getenv("LANGFUSE_SECRET_KEY")
    if not (base and public and secret and snapshot.trace_id):
        return "local"
    try:
        async with httpx.AsyncClient(auth=(public, secret), timeout=6) as client:
            response = await client.post(
                base + "/api/public/scores",
                json={
                    "id": str(snapshot.id),
                    "name": "user-feedback",
                    "traceId": snapshot.trace_id,
                    "value": value,
                    "dataType": "BOOLEAN",
                },
            )
            response.raise_for_status()
        return "sent"
    except httpx.HTTPError:
        return "retry"


@asynccontextmanager
async def tracing_lifespan(app):
    provider = TracerProvider(
        resource=Resource.create(
            {"service.name": os.getenv("OTEL_SERVICE_NAME", "agent-workbench-api")}
        )
    )
    provider.add_span_processor(recent)
    if os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(SharedSpans(OTLPSpanExporter()))
    app.state.tracer = provider.get_tracer("agent-workbench")
    try:
        yield
    finally:
        app.state.tracer = default_tracer
        provider.shutdown()
