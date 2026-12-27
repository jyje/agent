"""Graphs registered with Aegra using the shared multi-provider registry.

Aegra supplies the persistent checkpointer. Graphs are built lazily per request
from ``config['configurable']`` so the server supports a full list of providers
and models (never a single locked LLM_PROVIDER) and never stores API keys in
checkpoint configs.
"""

from __future__ import annotations

import os
from pathlib import Path

from agent_workbench_core import (
    ProviderConfigurationError,
    ProviderSpec,
    build_chat_agent,
    build_chat_model,
    default_model,
    load_provider_specs,
    make_chat_model,
    model_timeout,
    valid_model_id,
)
from agent_workbench_core.runtime import workflow
from agent_workbench_core.workflow_execution import (
    BUILTIN_TASK_HANDLERS,
    build_workflow_executor,
    review_handler,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableConfig

from apps.api.aegra.telemetry import WorkerTracing, traced_task


def _data_dir() -> Path | None:
    configured = os.getenv("AGENT_STATE_PATH", "").strip()
    if configured:
        return Path(configured).expanduser().parent
    default_dir = Path.home() / ".jyje" / "agent"
    if default_dir.is_dir():
        return default_dir
    return Path("/var/lib/jyje-agent") if Path("/var/lib/jyje-agent").is_dir() else None


class MissingModel(BaseChatModel):
    """Stands in while a server has no default model.

    Aegra also builds the graph to read or change a thread's state, and then it passes no model.
    So building must work, and only a run that chose no model may fail.
    """

    @property
    def _llm_type(self) -> str:
        return "missing"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise ProviderConfigurationError("Choose a model, or set LLM_MODEL to a default one.")


def resolve_server_model(configurable: dict | None):
    """Resolve a chat model from Aegra's full server-side provider list."""
    cfg = configurable or {}
    requested_provider = str(cfg.get("provider") or "").strip()
    requested_model = str(cfg.get("model") or "").strip()
    requested_effort = str(cfg.get("effort") or "").strip() or None

    if requested_provider == "fake":
        # The Gallery's Tests tab needs its fixed replies on every server. It is not listed as a model to pick.
        return make_chat_model(provider="fake")

    specs: list[ProviderSpec] = load_provider_specs(data_dir=_data_dir(), env=os.environ)
    by_id = {spec.id: spec for spec in specs}

    if not requested_provider or requested_provider == "server":
        if not requested_model and not default_model()[1]:
            return MissingModel()
        return make_chat_model(model=requested_model or None)

    spec = by_id.get(requested_provider)
    if spec is None:
        # Also allow matching by provider type when unambiguous.
        matches = [item for item in specs if item.type == requested_provider]
        if len(matches) == 1:
            spec = matches[0]
    if spec is None:
        raise ValueError(f"Provider '{requested_provider}' is not configured on this Aegra server.")

    chosen_model = requested_model
    if not chosen_model:
        provider, name = default_model()
        chosen_model = name if provider == spec.id else next(iter(spec.static_models), "")
    elif not valid_model_id(chosen_model):
        # Users add their own IDs, so the provider and its key decide what may run.
        raise ValueError(f"Model '{chosen_model[:80]}' is not a valid model ID.")

    return build_chat_model(spec, chosen_model or None, effort=requested_effort, timeout=model_timeout())


pipeline = workflow.compile()


def planned_workflow(config: RunnableConfig | None = None):
    configurable = (config or {}).get("configurable") if isinstance(config, dict) else None
    handlers = dict(BUILTIN_TASK_HANDLERS)
    if configurable and (configurable.get("provider") or configurable.get("model")):
        handlers["llm_review"] = review_handler(resolve_server_model(configurable))
    if os.getenv("AGENT_FORWARD_TRACE_CONTEXT") == "1":
        handlers = {name: traced_task(handler, name) for name, handler in handlers.items()}
    return build_workflow_executor(handlers).compile()


def chat(config: RunnableConfig | None = None):
    configurable = (config or {}).get("configurable") if isinstance(config, dict) else None
    model = resolve_server_model(configurable)
    middleware = [WorkerTracing()] if os.getenv("AGENT_FORWARD_TRACE_CONTEXT") == "1" else []
    return build_chat_agent(model, checkpointer=None, middleware=middleware)
