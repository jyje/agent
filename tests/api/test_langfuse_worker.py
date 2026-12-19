"""Check the worker boundary independently of Docker and live credentials."""

import asyncio

import pytest
from agent_workbench_core.workflow_execution import WorkflowExecution
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from apps.api.aegra import telemetry
from scripts.check_kind_langfuse import linked, review_plan


def test_worker_restores_parent_and_clears_context(monkeypatch):
    sink = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(sink))
    tracer = provider.get_tracer("test")
    config = {
        "workbench_traceparent": "00-" + "1" * 32 + "-" + "2" * 16 + "-01",
        "workbench_session_id": "session",
        "workbench_operation_id": "operation",
    }
    monkeypatch.setattr(telemetry, "get_config", lambda: {"configurable": config})
    monkeypatch.setattr(telemetry, "worker_tracer", lambda: tracer)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://unused")

    async def task(value):
        with tracer.start_as_current_span("model"):
            return value

    with tracer.start_as_current_span("unrelated") as previous:
        wrapped = telemetry.traced_task(task, "llm_review")
        assert asyncio.run(wrapped("review")) == "review"
        assert trace.get_current_span() is previous
        config.clear()
        with telemetry.worker_span("no-parent"):
            assert trace.get_current_span() is previous
    model, worker, _ = sink.get_finished_spans()
    assert worker.context and worker.context.trace_id == int("1" * 32, 16)
    assert worker.parent and worker.parent.span_id == int("2" * 16, 16)
    assert model.parent and model.parent.span_id == worker.context.span_id
    assert worker.attributes and worker.attributes["session.id"] == "session"
    provider.shutdown()


def test_lab_plan_and_trace_reject_missing_or_unlinked_generation():
    execution = WorkflowExecution.model_validate(review_plan())
    (edge,) = execution.plan.dependencies
    assert execution.steps[edge.to_task_id].handler == "llm_review"
    rows = []
    for name, parent in [
        ("POST /runs", None),
        ("agent.run", "POST /runs"),
        ("aegra.task.normalize_text", "agent.run"),
        ("aegra.task.llm_review", "agent.run"),
    ]:
        rows.append(
            {
                "traceId": "t",
                "id": name,
                "parentObservationId": parent,
                "type": "SPAN",
                "name": name,
                "metadata": {
                    "attributes.agent.run.id": "r",
                    "attributes.session.id": "r",
                },
            }
        )
    assert not linked(rows, "t", "r", "pipeline")
    rows.append(
        {
            "traceId": "t",
            "name": "model",
            "type": "GENERATION",
            "parentObservationId": "aegra.task.llm_review",
            "usageDetails": {"total": 12, "output": 2},
            "metadata": {"resourceAttributes.service.name": "langfuse-ai-gateway"},
        }
    )
    assert linked(rows, "t", "r", "pipeline")
    rows[-1]["parentObservationId"] = "some-other-run"
    with pytest.raises(AssertionError):
        linked(rows, "t", "r", "pipeline")
