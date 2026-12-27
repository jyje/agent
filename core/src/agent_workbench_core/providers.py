"""Select a chat model independently of its agent runtime."""

import math
import os

from langchain_core.language_models.chat_models import BaseChatModel
from opentelemetry.propagate import inject

from .fake_llm import FakeLLM

DEFAULT_MODELS = {
    "fake": "pattern",
    "openai": "gpt-4.1-mini",
    "codex": "gpt-5.6-luna",
    "nim": "nvidia/nemotron-3.5-lightning-30b-a3b",
    "openrouter": "",
    "litellm": "",
    "openai-compatible": "",
    "anthropic-compatible": "",
}


class ProviderConfigurationError(ValueError):
    """The selected provider needs setup before a run can start."""


def _require(name: str) -> str:
    if value := os.getenv(name, "").strip():
        return value
    raise ProviderConfigurationError(f"Set {name} to use the selected provider.")


def _trace_clients(transport, timeout: float) -> dict:
    if os.getenv("AGENT_FORWARD_TRACE_CONTEXT") != "1":
        return {}

    def add_context(request):
        inject(request.headers)

    async def add_async_context(request):
        add_context(request)

    return {
        "http_client": transport.Client(timeout=timeout, event_hooks={"request": [add_context]}),
        "http_async_client": transport.AsyncClient(timeout=timeout, event_hooks={"request": [add_async_context]}),
    }


def default_model(provider: str | None = None, model: str | None = None) -> tuple[str, str]:
    """Provider and model from explicit settings or the environment. The model is empty when unset."""
    legacy = os.getenv("AGENT_MODEL", "").strip()
    prefix, separator, suffix = legacy.partition(":")
    legacy_provider = prefix.lower() if separator and prefix.lower() in DEFAULT_MODELS else ""
    selected = (provider or os.getenv("LLM_PROVIDER") or legacy_provider or "openai").strip().lower()
    if selected not in DEFAULT_MODELS:
        raise ProviderConfigurationError(f"LLM_PROVIDER must be one of: {', '.join(DEFAULT_MODELS)}.")
    legacy_model = suffix if legacy_provider == selected else legacy if not legacy_provider else ""
    return selected, (model or os.getenv("LLM_MODEL") or legacy_model or DEFAULT_MODELS[selected]).strip()


def model_timeout() -> float:
    try:
        timeout = float(os.getenv("LLM_TIMEOUT") or "180")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError
    except ValueError:
        raise ProviderConfigurationError("LLM_TIMEOUT must be a positive number of seconds.") from None
    return timeout


def make_chat_model(*, provider: str | None = None, model: str | None = None) -> BaseChatModel:
    """Create a LangChain-compatible model using explicit settings or the environment."""
    selected, name = default_model(provider, model)
    if selected == "fake":
        return FakeLLM(latency=float(os.getenv("AGENT_FAKE_LATENCY") or os.getenv("ORBIT_FAKE_LATENCY", "0.6")))
    if not name:
        raise ProviderConfigurationError("Choose a model, or set LLM_MODEL to a default one.")

    timeout = model_timeout()

    if selected == "codex":
        from langchain_openai.chat_models.codex import _ChatOpenAICodex
        from langchain_openai.chatgpt_oauth import DEFAULT_STORE_PATH

        if not DEFAULT_STORE_PATH.is_file():
            raise ProviderConfigurationError("Run python -m agent_workbench_core.codex_login to sign in.")
        return _ChatOpenAICodex(model=name, timeout=timeout)
    if selected == "nim":
        from langchain_nvidia_ai_endpoints import ChatNVIDIA

        base_url = os.getenv("NVIDIA_BASE_URL")
        options = {"model": name, "timeout": timeout}
        if base_url:
            options["base_url"] = base_url
        if key := os.getenv("NVIDIA_API_KEY"):
            options["api_key"] = key
        elif not base_url:
            options["api_key"] = _require("NVIDIA_API_KEY")
        if thinking := os.getenv("LLM_ENABLE_THINKING"):
            if thinking.lower() not in {"true", "false"}:
                raise ProviderConfigurationError("LLM_ENABLE_THINKING must be true or false.")
            options["model_kwargs"] = {"chat_template_kwargs": {"enable_thinking": thinking.lower() == "true"}}
        return ChatNVIDIA(**options)
    if selected == "openrouter":
        from langchain_openrouter import ChatOpenRouter

        return ChatOpenRouter(model=name, api_key=_require("OPENROUTER_API_KEY"), timeout=math.ceil(timeout))

    if selected == "anthropic-compatible":
        import httpx2
        from langchain_anthropic import ChatAnthropic

        base_url = _require("LLM_BASE_URL").rstrip("/")
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]
        credentials = {"auth_token": token, "api_key": None} if (token := os.getenv("LLM_AUTH_TOKEN")) else {
            "api_key": _require("LLM_API_KEY"), "auth_token": None
        }
        return ChatAnthropic(model=name, base_url=base_url, timeout=timeout,
                             **credentials, **_trace_clients(httpx2, timeout))

    from langchain_openai import ChatOpenAI

    if selected == "openai-compatible":
        import httpx

        endpoint = os.getenv("LLM_OPENAI_API", "chat-completions")
        if endpoint not in {"chat-completions", "responses"}:
            raise ProviderConfigurationError("LLM_OPENAI_API must be chat-completions or responses.")
        return ChatOpenAI(model=name, api_key=_require("LLM_API_KEY"), base_url=_require("LLM_BASE_URL"),
                          timeout=timeout, use_responses_api=endpoint == "responses",
                          **_trace_clients(httpx, timeout))
    if selected == "litellm":
        return ChatOpenAI(model=name, api_key=_require("LITELLM_API_KEY"),
                          base_url=_require("LITELLM_BASE_URL"), timeout=timeout,
                          stream_usage=True)
    return ChatOpenAI(model=name, api_key=_require("OPENAI_API_KEY"), timeout=timeout)
