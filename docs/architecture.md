# Architecture

[English](architecture.md) / [한국어](architecture-ko.md) / [Home](../README.md)

## Boundaries

```mermaid
flowchart LR
    NX["Next.js"] -->|"Same-origin /api"| DEV["Local FastAPI"]
    VU["Vue web"] -->|"Same-origin /api"| DEV
    INK["Ink TUI"] -->|"HTTP / SSE"| DEV
    TA["Tauri with Vue"] -->|"Authorized loopback HTTP"| SC["FastAPI sidecar"]
    DEV --> CORE["Python SDK"]
    SC --> CORE
    CLI["Typer CLI"] -->|"Direct SDK call"| CORE
    CORE --> LG["LangGraph pipeline"]
    CORE --> DA["Deep Agents chat"]
```

- `core/` builds as `agent-workbench-core`. It contains the pipeline graph, the conversational agent and its tools, and checkpoint configuration. FastAPI imports this SDK and handles HTTP and execution orchestration.
- `apps/api/fastapi/main.py` serves the shared app. `sidecar.py` starts that app for desktop on an available loopback port. Tauri supplies a per-launch bearer token and Vue waits for `/health` before enabling the composer.
- `packages/api-client` handles JSON, SSE, and the current conversation state. Both web frameworks render the same response shape using registry components for Message Scroller, Message, Bubble, and Input Group. Model responses render as Markdown, including tables, with [Streamdown](https://streamdown.ai) in Next.js and [Comark](https://comark.dev) in Vue. Both use the registry Code Block and the shared `typeset.css`. Raw HTML is reduced to safe formatting tags such as `<br>`, so scripts, event handlers and inline styles never reach the page. Images load from their HTTPS address. A YouTube address written as an image (`![title](https://youtu.be/…)`) or as an `<iframe>` becomes a sandboxed youtube-nocookie.com player, and any other frame is dropped. [shadcn/ui AI Elements](https://ui.shadcn.com/docs/ai-elements), [shadcn-vue Chat](https://www.shadcn-vue.com/docs/ai-elements/chat)

[Third-party notices](third-party-notices.md)

## Run lifecycle

| Endpoint | Behavior |
| --- | --- |
| `POST /runs` | Creates a run and schedules the selected runtime |
| `GET /runs/{id}` | Returns the latest snapshot |
| `GET /runs/{id}/events` | Streams snapshots with increasing revisions and accepts `Last-Event-ID` |
| `POST /runs/{id}/resume` | Submits an approval or rejection for a paused run |
| `POST /runs/{id}/cancel` | Cancels an active or waiting run |
| `GET /runs/{id}/observability` | Returns the run's redacted span tree, token totals, and rating |
| `POST /runs/{id}/feedback` | Stores a per-run helpfulness rating and optionally syncs Langfuse |
| `GET /sessions` | Lists the caller's persisted threads, ratings, and workspace token/feedback stats |
| `POST /auth/session` | Exchanges a configured access token for an `HttpOnly` session cookie |
| `GET /auth/oidc/login`, `GET /auth/oidc/callback` | Sign in with an OpenID Connect provider. Present only when [OIDC](oidc.md) is on |
| `POST /auth/guest` | Starts the [guest view](oidc.md#guest-view), which stores nothing. Present only when it is on |
| `POST /auth/logout` | Revokes the active session cookie |
| `GET /health` | Reports API readiness |

The pipeline prepares a draft, pauses at a LangGraph interrupt, and resumes with the user's decision. A completed chat turn can supply its `thread_id` when starting a follow-up. Each turn receives its own run ID. Durable stores (SQLite in direct mode, PostgreSQL with Aegra) replay stored SSE revisions in order. In-memory SSE (`AGENT_STATE_PATH=none`) can coalesce revisions. Next.js compression is disabled so small proxied SSE events reach the browser immediately.

## Local state

Next.js and Vue web share a user's runs on the same browser origin via an `HttpOnly` `agent_session` cookie, while isolating separate browsers, devices, and configured users (access tokens or [OIDC](oidc.md)). Tauri starts a separate API process authenticated with its per-launch sidecar token. Direct mode persists run snapshots, SSE revisions, LangGraph checkpoints, redacted spans, and ratings in SQLite (`~/.jyje/agent/state.sqlite3` by default, or `AGENT_STATE_PATH`). On startup, interrupted in-flight runs are marked failed while pending approvals and conversation checkpoints remain resumable. Aegra mode uses in-memory run snapshots unless `AGENT_RUN_DATABASE_URL` is set. Chat requires a configured model provider and network access with the default model.

## Aegra execution

FastAPI selects its runtime at startup. In `aegra` mode the LangGraph SDK dispatches registered graphs from `core/`. Aegra supplies the PostgreSQL checkpointer and the Compose lab configures Redis as the stream broker. The product API uses the same request and snapshot schema in both modes. [Aegra API](https://github.com/aegra/aegra/tree/main/libs/aegra-api)

A product thread ID also identifies its Aegra thread. When a pipeline pauses, FastAPI reads the approval request from the Aegra checkpoint. Resuming submits a new Aegra run on the same thread and keeps the product run ID stable.

With the shared store enabled, FastAPI updates `workbench.runs` and inserts the corresponding `workbench.run_events` revision in one PostgreSQL transaction. The update requires the expected prior revision, so concurrent decisions can dispatch one resume. Any replica can replay committed revisions after `Last-Event-ID`.

With `AGENT_AEGRA_RECOVERY=1`, that transaction also stores the approval decision and a stable operation ID. An API replica holds a PostgreSQL session advisory lock while dispatching or following the run. If that replica exits, another replica can claim the operation. A unique index on the operation ID in Aegra's run config prevents duplicate runs when a dispatch is retried. A replica finds an accepted run by its operation ID, polls its state, and publishes the final checkpoint result to the product SSE journal.

The recovery path uses Aegra 0.13.3 and a shared PostgreSQL database. FastAPI creates the uniqueness index at startup, so its database role needs permission to create the index on Aegra's `public.runs` table. Separate Compose tests stop FastAPI, Aegra, and Redis under controlled conditions while PostgreSQL stays available. After the Aegra worker dies, the broker-enabled worker reclaims the same run when its lease expires. [Dependency restart test](../README.md#aegra-and-redis-restart)

[Compose restart and replica test](../README.md#fastapi-restart-and-replica-failover)

[Langfuse inference gateway and OTLP tracing design](gateway-langfuse.md)

## Kubernetes deployment target

The [chart](../charts/agent/) manages FastAPI and Aegra with its workers in separate Deployments. Both have readiness probes, disruption budgets and hostname spread constraints. Aegra init containers serialize migrations using a PostgreSQL advisory lock. FastAPI waits for Aegra readiness. Web deployment is separate.

The [single-node kind lab](../README.md#helm-on-kind) uses local StatefulSets with PVCs. For external storage, set `local.enabled=false` and point `connectionSecret` to a Secret in the same namespace with `DATABASE_URL` and `REDIS_URL` keys. Only template rendering was tested for external storage.

## Verification

Use the pipeline in each client to check draft display, approval, and the completed result. The deterministic pipeline requires no API key. To verify the conversation path, check a word-count tool call and then ask a follow-up in the same thread. Run `pnpm generate:api` after changing the HTTP contract.
