# LLM providers

[English](providers.md) / [한국어](providers-ko.md) / [Home](../README.md)

The Python SDK exposes `make_chat_model(provider=..., model=...)`. FastAPI uses the same factory for Deep Agents chat. Set `LLM_PROVIDER` and `LLM_MODEL` in the API or sidecar process environment. A supplied Python argument overrides the matching environment variable. The existing `AGENT_MODEL=openai:gpt-4.1-mini` format remains supported. A provider change takes effect on process restart.

| `LLM_PROVIDER` | Settings |
| --- | --- |
| `fake` | No credentials or network access. The first matching regex rule for the latest message returns text or a tool call. |
| `nim` | `NVIDIA_API_KEY` for NVIDIA hosted NIM. Set `NVIDIA_BASE_URL` to the base URL of your NIM instance, such as `http://localhost:8001/v1`. Optional `LLM_ENABLE_THINKING=true` or `false` is passed to the NIM model's chat template. |
| `codex` | ChatGPT subscription using the experimental LangChain Codex OAuth adapter. Run `uv run python -m agent_workbench_core.codex_login`, optionally with `--device`, under the OS account that runs the agent. The default is `gpt-5.6-luna`. Set `LLM_MODEL` to a model available in your account if needed. The provider uses `~/.langchain/chatgpt-auth.json`. The Codex backend streams over HTTP even when Python `invoke()` returns one assembled response. |
| `openai-compatible` | Set `LLM_BASE_URL` (typically ending in `/v1`), `LLM_API_KEY` and `LLM_MODEL`. Uses Chat Completions by default. Set `LLM_OPENAI_API=responses` to select Responses. |
| `anthropic-compatible` | Set `LLM_BASE_URL` and `LLM_MODEL`. Use `LLM_API_KEY` for `x-api-key` authentication or `LLM_AUTH_TOKEN` for bearer authentication. Uses Anthropic Messages. |
| `litellm` | Existing LiteLLM Proxy configuration. Set `LITELLM_BASE_URL`, `LITELLM_API_KEY` and `LLM_MODEL` to use its OpenAI route. |
| `openrouter` | Set `OPENROUTER_API_KEY` and an OpenRouter model ID in `LLM_MODEL`. |
| `openai` | OpenAI API. Set `OPENAI_API_KEY`. The default model is `gpt-4.1-mini`. |

LiteLLM can use either generic adapter. Select the protocol supported by the gateway and model. Tool calls and streaming require support for those features on the selected route. [LiteLLM API endpoints](https://docs.litellm.ai/docs/supported_endpoints)

`LLM_TIMEOUT` defaults to 180 seconds. For agent tool calls, choose a model and endpoint that support tool calling. For model and provider configuration references, see [LangChain model providers](https://docs.langchain.com/oss/langchain/models) and [Codex adapter](https://reference.langchain.com/python/langchain-openai/chat_models/codex). The NIM and Codex settings follow the [Python AI pilot template](https://github.com/jyje/template-pilot-ai-python/tree/main/src/pilot_kit).

[Langfuse Rust Gateway settings and verification scenario](gateway-langfuse.md)

## FakeLLM examples

```sh
uv run python -m examples.fake_llm langchain
uv run python -m examples.fake_llm langgraph --stream
uv run python -m examples.fake_llm deepagents --stream
uv run python -m pytest
```

Each example runs with or without `--stream`. `FakeLLM.invoke()`, `ainvoke()`, `stream()` and `astream()` use the same rule evaluation. Rules can match user input or tool output. Tool-call rules run only when the named tool is bound. Supply `FakeRule` objects to `FakeLLM(rules=...)` to configure single-case fixtures.

```sh
LLM_PROVIDER=fake uv run uvicorn apps.api.fastapi.main:app --host 127.0.0.1 --port 8000
```

In Chat, send `Count words in one two three` to exercise actual tool execution and its streamed result without an external model call.

## A2UI example

```sh
uv run python -m examples.a2ui_form
uv run python -m examples.a2ui_form --wire
```

An offline agent shows a form as [A2UI](https://a2ui.org/specification/v1.0-a2ui/) v1.0 messages and answers the user's action. The `render_surface` tool checks the components against the basic catalog with `a2ui-core`. It returns the error to the model instead of sending an invalid surface. A renderer without a screen applies the messages, takes the typed name and the button click, and sends the action back with its bindings resolved. `--wire` prints the messages as JSON lines.
