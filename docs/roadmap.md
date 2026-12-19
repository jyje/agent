# Roadmap and repository boundaries

[English](roadmap.md) / [한국어](roadmap-ko.md) / [Home](../README.md)

## Where code belongs

| Area | Responsibility | Verification |
| --- | --- | --- |
| `core/` | Public Python SDK, chat models, agents, tools and workflows. It depends on neither FastAPI nor Typer. | `tests/core/` covers model selection, tool calls, and framework behavior. |
| `apps/api/fastapi/` | HTTP contract, run lifecycle, SSE and desktop sidecar startup. | `tests/api/` checks the ASGI contract and event payloads. |
| `apps/cli/` | Typer commands that import the SDK directly. | `tests/cli/` checks commands, streams, exit codes and approval prompts. |
| `apps/ui/` | Next.js, Vue, Tauri and Ink terminal interfaces using the HTTP contract. | Build each client and verify a small end-to-end flow through the visible UI. |
| `examples/` | Small, runnable examples for LangChain, LangGraph and Deep Agents. | Core scenarios exercise streamed and single-response paths with FakeLLM. |
| `notebooks/` | Interactive walkthroughs for developers. | Execute the offline notebook from a clean kernel. Assertions that enforce the contract belong in pytest. |
| `scripts/` | Repository tasks such as OpenAPI generation and sidecar packaging. | Verify each script through its actual output or build artifact. |

Cover each behavior where it originates. SDK tests exercise the behavior itself. API and CLI tests exercise each adapter's contract. Browser and desktop checks cover one vertical workflow per client, without repeating every provider case. External provider smoke tests are opt-in and need their own credentials.

## Status and milestones

- [x] Define the Python SDK and run LangGraph pipelines and Deep Agents chat through the web and desktop API.
- [x] Add FakeLLM with regex rules, tool calls, and streamed and single-response outputs. Add runnable LangChain, LangGraph and Deep Agents examples.
- [x] Add adapter paths for NVIDIA NIM, Codex subscription, LiteLLM Proxy, OpenRouter and the OpenAI API. Offline tests verify adapter construction or factory wiring.
- [x] Add Typer chat and pipeline commands, an executable notebook, and pytest groups by application boundary.
- [x] Verify live Codex subscription calls and all three LiteLLM routes using a deterministic upstream. [Measurements](provider-measurements.md)
- [x] Persist local Codex device login and check access to the selected model again on tab reload in Next.js and Vue. Reconnecting starts no inference.
- [x] Display session traces, nested spans, model calls and feedback in Observability. Refresh the selected running trace automatically.
- [x] Restore conversations, pending approvals and observations after a direct-mode API restart with per-user access controls.
- [x] Verify GitHub Copilot device login, its saved login and model list. Report a Copilot CLI that does not match the SDK when connecting.
- [x] Verify live GitHub Copilot inference, tool calls and workflow approval with the runtime built for the pinned SDK. [Measurements](provider-measurements.md#github-copilot-device-login)
- [ ] Verify live NVIDIA NIM, OpenRouter and OpenAI API calls with credentials.
- [x] Research the Langfuse Rust Gateway API and document the OTLP integration scenario. [Gateway scenario](gateway-langfuse.md)
- [x] Verify tool calls, SSE, and usage through the local Rust Gateway for Chat Completions, Responses, and Messages. [Measurements](provider-measurements.md#local-langfuse-ai-gateway-and-otel)
- [x] Export FastAPI and agent-run spans using OTLP/HTTP. Verify `traceparent` correlation and one observation per model call in the same project.
- [x] Attach separate tool execution and pipeline approval spans to their run traces. Verify them in the pinned Compose lab. [Reproduction](gateway-langfuse.md#isolated-compose-lab)
- [ ] Configure external Langfuse Web and Gateway endpoints and credentials in the Helm deployment and verify recovery.
- [x] Add the Aegra execution mode and verify ID mapping, approval and rejection, and SSE reconnection in Compose. [Reproduction](../README.md#execution-modes)
- [x] Store FastAPI run state and SSE revisions in PostgreSQL. Verify paused-run recovery on API restart and replica switch, plus concurrent approval, in Compose. [Reproduction](../README.md#fastapi-restart-and-replica-failover)
- [x] Verify recovery before Aegra dispatch, after acceptance without a linked run ID, and during active execution when FastAPI stops. [Reproduction](../README.md#recovery-during-dispatch-and-execution)
- [x] Restart Aegra and Redis independently in Compose during approval and execution, and verify SSE replay and duplicate approval handling. [Reproduction](../README.md#aegra-and-redis-restart)
- [x] Build separate Next.js and FastAPI deployment images and verify approval and SSE reconnection through the production web Compose stack. [Reproduction](../README.md#production-web-compose)
- [x] Verify the production images with Aegra on a fresh Compose project, including replica approval, SSE replay, and recovery after dependency restarts. [Reproduction](../README.md#production-web-with-aegra)
- [x] Cold-start a separate Langfuse Compose project and verify the three Gateway routes and trace correlation from the deployment API image. [Reproduction](gateway-langfuse.md#isolated-compose-lab)
- [ ] Verify cancellation under load and authorization across FastAPI replicas.
- [ ] Ship the Helm chart and verify recovery through an API or worker failure, backed by shared persistent state.
- [x] Add one build, install and launch check for the macOS and Windows desktop bundles, and a [workflow](../.github/workflows/desktop.yml) that runs it on both. The check passed on macOS ARM64. [Commands](../README.md#desktop)
- [ ] Run the desktop workflow on Windows x64 for the first time and fix what it finds. Sign and notarize the installers.
- [x] Add an Ink TUI under `apps/ui/tui/` as an interactive client of the shared HTTP API. Typer remains the direct SDK interface for scripting and one-shot commands.
- [x] Add OpenAI-compatible and Anthropic-compatible gateway adapters.
- [x] Override the to-do middleware with a dependency-aware DAG (`DagTodoMiddleware`), render the shared `Progress` artifact in DAG and dashed-elbow list views across Next.js, Vue, and Gallery, and add shared Gallery auto-play controls.
- [x] Persist grouped OpenAI, Anthropic, and Google AI (Gemini) API providers with unique editable names in the local app folder, allow trusted private LAN origins to persist device logins, and auto-reconnect saved accounts on session open.
- [x] Add durable session controls (inline rename, pin, search, delete), LangGraph SQLite/PostgreSQL checkpoint forking with parent lineage, and three-tier run-end response telemetry (latency, TTFT, TPS, tokens, effort). [Design doc](telemetry-and-checkpoints.md)

## Basic commands

```sh
uv sync
uv run agent-workbench chat --provider fake --stream "Count words in one two three"
uv run agent-workbench pipeline --decision approve "one   two"
uv run python -m pytest
pnpm --filter @workbench/api-client test
pnpm --filter @workbench/tui start
uv run --group notebooks jupyter lab
```

Omit `--decision` to review a draft interactively. The Ink TUI connects to the running FastAPI server. Typer commands run directly against the SDK. [Typer commands](https://typer.tiangolo.com/tutorial/commands/) · [Typer testing](https://typer.tiangolo.com/tutorial/testing/)
