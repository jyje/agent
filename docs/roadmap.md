# Roadmap and repository boundaries

[English](roadmap.md) / [한국어](roadmap-ko.md) / [Home](../README.md)

## Long-term security work

[Issue #4](https://github.com/jyje/agent/issues/4) tracks the Zod advisory across Next.js and Vue/Tauri. A2UI currently depends on Zod 3. Keep the alerts open, review input limits and verify schema handling and replay before adopting a patched version.

## Where code belongs

| Area | Responsibility | Verification |
| --- | --- | --- |
| `core/` | Public Python SDK, chat models, agents, tools and workflows. It depends on neither FastAPI nor Typer. | `tests/core/` covers model selection, tool calls, and framework behavior. |
| `apps/api/fastapi/` | HTTP contract, run lifecycle, SSE and desktop sidecar startup. | `tests/api/` checks the ASGI contract and event payloads. |
| `apps/cli/` | Typer commands that import the SDK directly. | `tests/cli/` checks commands, streams, exit codes and approval prompts. |
| `apps/ui/` | Next.js, Vue, Tauri and Ink terminal interfaces using the HTTP contract. | Build each client and verify a small end-to-end flow through the visible UI. |
| `examples/` | Small, runnable examples for LangChain, LangGraph, Deep Agents and A2UI. | Core scenarios exercise streamed and single-response paths with FakeLLM. The A2UI example checks surface validation and an action round trip. |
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
- [x] Connect Helm to external Langfuse Web and Gateway through an existing Secret. Verify two Qwen chat turns, review and approval traces, and Web and Gateway recovery on kind. [Results](../README.md#external-langfuse-on-kind) · [Reproduction](gateway-langfuse.md#external-langfuse-on-kind)
- [x] Add the Aegra execution mode and verify ID mapping, approval and rejection, and SSE reconnection in Compose. [Reproduction](../README.md#execution-modes)
- [x] Store FastAPI run state and SSE revisions in PostgreSQL. Verify paused-run recovery on API restart and replica switch, plus concurrent approval, in Compose. [Reproduction](../README.md#fastapi-restart-and-replica-failover)
- [x] Verify recovery before Aegra dispatch, after acceptance without a linked run ID, and during active execution when FastAPI stops. [Reproduction](../README.md#recovery-during-dispatch-and-execution)
- [x] Restart Aegra and Redis independently in Compose during approval and execution, and verify SSE replay and duplicate approval handling. [Reproduction](../README.md#aegra-and-redis-restart)
- [x] Build separate Next.js and FastAPI deployment images and verify approval and SSE reconnection through the production web Compose stack. [Reproduction](../README.md#production-web-compose)
- [x] Verify the production images with Aegra on a fresh Compose project, including replica approval, SSE replay, and recovery after dependency restarts. [Reproduction](../README.md#production-web-with-aegra)
- [x] Cold-start a separate Langfuse Compose project and verify the three Gateway routes and trace correlation from the deployment API image. [Reproduction](gateway-langfuse.md#isolated-compose-lab)
- [x] Verify cross-replica cancellation under load, per-user authorization and cancellation after losing the executing API. [Reproduction](#replica-cancellation-check)
- [x] Deploy the [Helm chart](../charts/agent/) on kind with two FastAPI and two Aegra Pods sharing PostgreSQL and Redis. Verify approval, resume, cancellation and SSE replay across Pod loss in [six scenarios](../README.md#helm-on-kind). Node and datastore failover remain outside this check.
- [x] Connect stable PostgreSQL and Redis HA writer endpoints with Helm. Verify approval, resume and SSE replay across CloudNativePG and Sentinel failover on kind. [Reproduction](kind-ha.md)
- [x] Add a PVC-backed OpenTelemetry Collector queue. Recover all three approval observations after a 332.29 s Langfuse outage with both Collector Pods replaced during the outage. [Reproduction](kind-ha.md)
- [x] Add one build, install and launch check for the macOS and Windows desktop bundles, and a [workflow](../.github/workflows/desktop.yml) that runs it on both. The check passed on macOS ARM64 and [Windows x64](https://github.com/jyje/agent/actions/runs/50560387804). [Commands](../README.md#desktop)
- [ ] Sign and notarize the desktop installers.
- [x] Add an Ink TUI under `apps/ui/tui/` as an interactive client of the shared HTTP API. Typer remains the direct SDK interface for scripting and one-shot commands.
- [x] Add OpenAI-compatible and Anthropic-compatible gateway adapters.
- [x] Override the to-do middleware with a dependency-aware DAG (`DagTodoMiddleware`), render the shared `Progress` artifact in DAG and dashed-elbow list views across Next.js, Vue, and Gallery, and add shared Gallery auto-play controls.
- [x] Persist grouped OpenAI, Anthropic, and Google AI (Gemini) API providers with unique editable names in the local app folder, allow trusted private LAN origins to persist device logins, and auto-reconnect saved accounts on session open.
- [x] Add durable session controls (inline rename, pin, search, delete), LangGraph SQLite/PostgreSQL checkpoint forking with parent lineage, and three-tier run-end response telemetry (latency, TTFT, TPS, tokens, effort). [Design doc](telemetry-and-checkpoints.md)
- [x] Add routes for home, sessions, observability, settings and Gallery. Restore checkpoint `state.messages` on session deep links and migrate legacy Orbit data to `jyje/agent`.
- [x] Add `render_surface` and `update_surface_data` agent tools that validate A2UI v1.0 messages before they are shown, and a Gallery A2UI tab that renders them in Next.js (`@a2ui/react`) and Vue (own renderer on `@a2ui/web_core`).
- [x] Stream reasoning deltas, render collapsible reasoning and tool cards, group models by provider and generate titles from the first turn. Record Langfuse and OTel GenAI attributes on model and tool spans.
- [x] Share the [execution contract](../apps/api/fastapi/execution_runtime.py) across local LangChain and remote Aegra with live runtime switching in Settings, cloud deployment guards, and an allowlisted local launcher under `~/.jyje/agent/bin/`. The [standalone Aegra server](../compose.aegra-server.yml) and FastAPI expose `/providers/catalog` with configuration-hash merging of static and discovered models and a one-hop discovery limit.
- [x] Add OIDC sign-in as an optional FastAPI plugin with Next.js and Vue sign-in pages, Helm chart values, and an authentik setup guide. [OIDC guide](oidc.md)
- [x] Prioritize model discovery with per-user provider settings, server-model selection and discovery editing in Settings, and Helm provider values. [Providers](providers.md)
- [x] Render replies with official shadcn components, embed images and YouTube videos, replay every Gallery tab as one conversation, and add a Gallery Tests tab backed by an isolated test workspace.
- [x] Standardize the [Helm chart](../charts/agent/) for single-Application GitOps (`externalPostgres`, `externalRedis` with RFC 3986 percent-encoded secret URLs and cluster-mode guard, top-level `ingress`, `extraResources`, shared labels, and scheduling/metadata controls). [Production guide](production.md)
- [x] Add an opt-in, cleanly isolated Redis Cluster adapter for Aegra (`apps/api/aegra/redis_cluster.py`, enabled via `REDIS_CLUSTER_MODE=true`) without affecting local or standalone/Sentinel runtimes.
- [x] Add an isolated guest view (`guest.enabled`) that proxies guest traffic to an in-memory offline server with no storage, secrets, or egress, keeps guest state out of browser storage, and hides the access-token form at public addresses when another sign-in method exists. [OIDC and guest guide](oidc.md)

## Replica cancellation check

The [test overlay](../compose.replica-test.yml) uses ephemeral loopback ports and two test identities. The [check](../scripts/check_replica_cancellation.py) temporarily blocks checkpoint writes, stops one API abruptly and restarts it. Use a separate, empty Compose project.

```sh
docker compose -p agent-cancel-check -f compose.aegra.yml -f compose.replica-test.yml --profile replicas up --build -d --wait
uv run python -m scripts.check_replica_cancellation
docker compose -p agent-cancel-check -f compose.aegra.yml -f compose.replica-test.yml --profile replicas down -v
```

- Use `remote` mode with PostgreSQL and `AGENT_AEGRA_RECOVERY=1`. Either replica can record a cancellation for the current operation after checking ownership. Only the claim holder interrupts Aegra and writes the final SSE event. If confirmation takes longer than ten seconds, the API returns `503` with `Retry-After` and retains the request.
- Submit duplicate cancellations to the opposite replica for eight active and four queued operations. Verify eight interrupted upstream runs, no queued dispatches, contiguous SSE revisions and a single terminal event on both APIs.
- Expect `401` for missing or invalid credentials and `404` for another user's runs and sessions. Verify cookie revocation across replicas, cancellation at approval and recovery without redispatch when the executing API stops after approval.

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
