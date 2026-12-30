<div align="center">

# jyje/agent

<img src="packages/design-tokens/jyje.png" width="112" height="112" alt="jyje logo" />

A full-stack LLM agent template for Kubernetes, local development, and installable desktop apps.

[![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/badge/uv-5332A8?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![Deep Agents](https://img.shields.io/badge/Deep%20Agents-21534B?style=flat-square)](https://docs.langchain.com/oss/python/deepagents/overview)
[![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=flat-square&logo=langgraph&logoColor=white)](https://docs.langchain.com/oss/python/langgraph/overview)
[![FastAPI](https://img.shields.io/badge/FastAPI-007F73?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Uvicorn](https://img.shields.io/badge/Uvicorn-3C4858?style=flat-square)](https://www.uvicorn.org/)
[![OpenAPI](https://img.shields.io/badge/OpenAPI-497900?style=flat-square&logo=openapiinitiative&logoColor=white)](https://www.openapis.org/)

[![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Next.js](https://img.shields.io/badge/Next.js-000000?style=flat-square&logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-087EA4?style=flat-square&logo=react&logoColor=white)](https://react.dev/)
[![Vue](https://img.shields.io/badge/Vue-267457?style=flat-square&logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![Vite](https://img.shields.io/badge/Vite-654FF0?style=flat-square&logo=vite&logoColor=white)](https://vite.dev/)
[![shadcn/ui](https://img.shields.io/badge/shadcn%20ui-18181B?style=flat-square&logo=shadcnui&logoColor=white)](https://ui.shadcn.com/)
[![shadcn-vue](https://img.shields.io/badge/shadcn--vue-2E5143?style=flat-square)](https://www.shadcn-vue.com/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-087AA5?style=flat-square&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

[![Node.js](https://img.shields.io/badge/Node.js-417E38?style=flat-square&logo=nodedotjs&logoColor=white)](https://nodejs.org/)
[![Corepack](https://img.shields.io/badge/Corepack-3C4858?style=flat-square)](https://github.com/nodejs/corepack)
[![pnpm](https://img.shields.io/badge/pnpm-996400?style=flat-square&logo=pnpm&logoColor=white)](https://pnpm.io/)
[![Rust](https://img.shields.io/badge/Rust-262626?style=flat-square&logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![Tauri](https://img.shields.io/badge/Tauri-126B81?style=flat-square&logo=tauri&logoColor=white)](https://v2.tauri.app/)
[![PyInstaller](https://img.shields.io/badge/PyInstaller-3C4858?style=flat-square)](https://pyinstaller.org/)
[![OpenAI API](https://img.shields.io/badge/OpenAI%20API-343541?style=flat-square)](https://platform.openai.com/docs/)

[![Langfuse AI Gateway](https://img.shields.io/badge/Langfuse%20AI%20Gateway-43536B?style=flat-square)](https://langfuse.com/docs/gateway/overview)
[![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-4051B5?style=flat-square&logo=opentelemetry&logoColor=white)](https://opentelemetry.io/)

**Planned deployment and integration**

[![Aegra](https://img.shields.io/badge/Aegra-43536B?style=flat-square)](https://www.aegra.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Helm](https://img.shields.io/badge/Helm-0F1689?style=flat-square&logo=helm&logoColor=white)](https://helm.sh/)
[![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?style=flat-square&logo=kubernetes&logoColor=white)](https://kubernetes.io/)

[English](README.md) / [한국어](README-ko.md) / [Architecture](docs/architecture.md) / [Roadmap](docs/roadmap.md)

</div>

## Overview

The template combines conversational Deep Agents and LangGraph pipelines with human approval. The deployment targets are high-availability Kubernetes via Helm, local development, and installable desktop apps. Local execution and desktop packaging on macOS ARM64 and Windows x64 have been verified. The Helm chart has passed API and worker Pod recovery tests on kind.

Use the chat to ask a question, see tool activity, and continue the conversation. Select **Workflow** to submit text, inspect its draft, and approve, reject, or cancel the run. Next.js, Vue, and the macOS and Windows Tauri targets use the same FastAPI contract. Tauri bundles the Vue interface.

## Agent landscape

Solid connections are implemented. Dotted connections are planned.

```mermaid
flowchart TB
    UI["Web: Next.js · Vue | Terminal UI: Ink"] --> API["FastAPI · OpenAPI · SSE"]
    Desktop["Desktop: Tauri · Vue"] --> Sidecar["Local FastAPI sidecar"]
    CLI["Typer CLI · scripts · Jupyter"] --> Core["core/ · Python SDK"]
    API -->|"Direct"| Core
    API -->|"LangGraph SDK"| AgentAPI["Aegra"]
    AgentAPI --> Core
    AgentAPI -->|"Graph checkpoints"| Postgres["PostgreSQL"]
    AgentAPI --> Redis["Redis stream broker"]
    API -->|"Run state and SSE revisions"| Postgres
    Sidecar --> Core
    Core --> Runtime["Deep Agents chat · LangGraph approval pipeline"]
    Runtime --> Models["FakeLLM · direct providers · compatible APIs"]
    Models --> LiteLLM["LiteLLM Proxy"]
    Models --> Gateway["Langfuse AI Gateway · Rust"]
    Gateway --> Upstream["Connected model providers"]
    Gateway --> Traces["Langfuse Web · model observations and app traces"]
    API -->|"OpenTelemetry · OTLP/HTTP"| Traces
    AgentAPI -->|"OpenTelemetry · OTLP/HTTP"| Traces
    Cluster["Helm · kind"] --> API
```

| Area | Capabilities | Toolchain and status |
| --- | --- | --- |
| Agent SDK | Chat and tool calls, pipeline approval and resume | [`core/`](core/) · Python, uv, LangChain, Deep Agents, LangGraph · Implemented |
| Application API | Create, inspect, cancel, approve and reconnect to runs | [FastAPI](apps/api/fastapi/) · OpenAPI, Uvicorn, [shared TypeScript client](packages/api-client/) · Implemented |
| Execution modes | In-process runs or Aegra-backed chat and pipelines | [FastAPI, LangGraph SDK, Aegra, PostgreSQL, Redis](#execution-modes) · Compose verified for approval, rejection and SSE reconnection |
| Run recovery | Recover paused, dispatching and active runs after FastAPI failure, and replay SSE | [FastAPI replicas and PostgreSQL](#fastapi-restart-and-replica-failover) · Verified in Compose |
| Web containers | Serve Next.js and FastAPI as separate deployment images | [Production web Compose](#production-web-compose) · Same-origin API and SSE |
| Dependency recovery | Recover pipelines after separate Aegra and Redis restarts | [Aegra and Redis restart test](#aegra-and-redis-restart) · Verified in Compose |
| Interfaces | Deep Agents conversation and Pipeline workspace, terminal chat and approval, desktop app | [Next.js](apps/ui/next/) uses shadcn/ui AI Elements. [Vue](apps/ui/vue/) and [Tauri](apps/ui/tauri/) use shadcn-vue AI Elements. [Ink](apps/ui/tui/) renders the terminal UI. |
| Direct use and verification | One-shot SDK commands, walkthroughs and regression tests | [Typer](apps/cli/), [examples](examples/), [Jupyter](notebooks/), [pytest](tests/), FakeLLM · Implemented |
| Inference providers | Direct providers and OpenAI- and Anthropic-compatible APIs | [Codex, NIM, OpenRouter, OpenAI](docs/providers.md) · Adapters implemented, live Codex and local LiteLLM Proxy [verified](docs/provider-measurements.md) |
| Inference gateway | Native API routing and model-call observations | [Langfuse Rust Gateway](docs/gateway-langfuse.md) · Compatible adapters reused, three routes verified against the local Rust gateway |
| Observability | Correlate FastAPI and agent runs with model observations | [OpenTelemetry → Langfuse Web](docs/gateway-langfuse.md) · Run, tool, and approval spans verified locally · [Live inference and recovery on kind](#external-langfuse-on-kind) |
| Kubernetes | Resume, cancel and replay SSE across API and worker Pod failures | [Helm chart](charts/agent/) · [Verified on kind](#helm-on-kind) |

[Chat and tool execution sequence](docs/gateway-langfuse.md#chat-and-tool-execution) · [Pipeline approval sequence](docs/gateway-langfuse.md#pipeline-approval)

## Quick start

Install Python 3.11 or newer, uv, and Node.js supported by the latest Corepack. Corepack 0.37 supports Node.js 22.22.2+ on 22.x, 24.15.0+ on 24.x, and 26+. Install Corepack once and use the repository's pinned pnpm version. [Corepack installation](https://github.com/nodejs/corepack#how-to-install)

```sh
npm install --global corepack@latest
corepack enable pnpm
corepack install --global pnpm@latest
pnpm install --frozen-lockfile
uv sync
pnpm dev
```

`pnpm dev` starts Next.js and FastAPI together. Next.js uses Fast Refresh, and FastAPI reloads when Python files in `apps/api/fastapi/` or `core/src/` change. Next.js proxies `/api` to FastAPI. To work on one process, use `pnpm dev:api` or `pnpm dev:web`. To use Vue, start `pnpm --filter @workbench/vue dev` in another terminal.

| Surface | Address |
| --- | --- |
| Next.js | [127.0.0.1:3000](http://127.0.0.1:3000) |
| Vue | [localhost:1420](http://localhost:1420) |
| FastAPI OpenAPI docs | [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |

Select **Workflow** to see draft preparation, human review, and the result as separate stages. Choose **Try text cleanup**, submit the example, then select **Approve** or **Reject**. In **Deep Agents**, choose **Count words** to try a streamed conversation with a tool call. The development API defaults to FakeLLM. Set `LLM_PROVIDER` before starting the API to select another provider. Direct mode persists conversations, pending approvals, and observations in SQLite (`~/.jyje/agent/state.sqlite3` or `AGENT_STATE_PATH`) across FastAPI restarts. [LLM provider guide](docs/providers.md)

### Personal model settings

In **Deep Agents**, select **AI review**, submit the prompt and approve the proposed operations. The word counter and the model reviewer run in parallel. Select **AI review** in the DAG to inspect its result. **Plan a workflow** uses an uppercase transformation in the parallel branch. **Make a to-do list** and **Count words** demonstrate individual tools. The **Workflow** tab runs a separate draft approval example with a model-generated progress update.

Open **Settings** in the sidebar of [Next.js](http://localhost:3000) or [Vue](http://localhost:1420). Select English or Korean and enable multiple providers. Search the connected catalogs in the prompt input. Switching models starts a new thread. Each example fills the editor so you can check the mode before sending.

| Mode | Setup and behavior |
| --- | --- |
| FakeLLM | Offline pattern matches. Simulated replies wait about 600 ms per inference and stream at roughly 200 estimated tokens/s. The review task waits 2.5 s. |
| No LLM | Workflow only. Draft, checks and approval run without a generated progress summary. |
| OpenAI / NVIDIA NIM | Enter temporary keys separately. The API requests each provider's `/v1/models` and filters out known non-chat models. Listing does not guarantee tool support, quota or inference access. |
| Codex | Install the Codex CLI on the API host. Approve the code at the [OpenAI device login](https://developers.openai.com/codex/auth/). The app server runs in an isolated home and supplies the model list. |
| GitHub Copilot | For local use, run `uv run python -m copilot download-runtime` on the API host. It downloads the runtime that matches the SDK and verifies its checksum. Also install the GitHub Copilot CLI, which handles sign-in. Agent starts device login with a private temporary Copilot home and disables the shared keychain. The local API keeps CLI login state in a private directory. To use your own app instead, set `GITHUB_COPILOT_CLIENT_ID` on the API to your [device-enabled OAuth app](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps). Sign in with a Copilot-enabled account. The Copilot SDK lists models allowed by policy. |
| Server default | Use the host configuration. Aegra manages model selection remotely. Gallery uses its own server configuration. |

Use a trusted API and localhost or HTTPS for credentials. Set `AGENT_USER_TOKENS` (`alice=token1,bob=token2` or JSON) or `AGENT_API_TOKEN` to require per-user authentication across Web, TUI, and API calls, or let web users sign in with an [OIDC provider](docs/oidc.md), and redact `X-Agent-Key` in logs. Without required sign-in, each browser receives an isolated `HttpOnly` session cookie so separate browsers and devices cannot inspect or approve one another's runs. Unchecking a provider or reloading clears its browser credentials. The API keeps device sessions for up to one hour after authorization. Use a single direct API worker for these sessions. The CLI adapters return structured replies and request tools through Agent. Live calls can incur charges during planning and after approval.

**Debugging from a phone over WireGuard**. Open the private IPv4 address, check the host and port under **Settings**, then enable **Allow models on this private address** and start Codex device login. This opt-in applies to this tab and origin. Your phone signs in separately from the saved desktop login and needs a fresh login after reload. HTTP has no transport encryption of its own. The app cannot detect VPN coverage. Use this only on a trusted path from the device to the API. Turning the option off disconnects temporary providers.

Device codes can be copied by clicking the code or its copy icon. In local development (localhost or 127.0.0.1 on ports 1420/3000 with a loopback API on port 8000), device logins persist under `~/.jyje/agent/auth/{codex,copilot}` on the API host. The private directories can contain plaintext credentials and Copilot CLI state. Keep them out of backups and version control. Unchecking disconnects the browser grant and keeps these files. Check again to load the saved login. To forget a device, disconnect it, remove its provider directory and revoke the grant at the provider. Hosted deployments keep the temporary flow.

In local direct mode, selecting a Codex model in the prompt saves only its ID in this tab’s `sessionStorage`. Reloading checks the saved device login and catalog again. Sending and approving require access to the same model. Switching models or disabling Codex clears the preference. Reloading never starts inference or resubmits a request.

Choose a trace within **Observability** to see the run result, aggregated token usage, and nested spans. Expand an inference to inspect model, provider, duration, requested tools and token counts when the provider reports them. The run supplies the visible input and output. Raw chat content is excluded from the local span records. While a running trace is open, the panel fetches finished spans about once a second. Children nest under their parent when it finishes. The panel reads once more on approval wait or completion and stops polling when closed.

**New session** creates a history entry on first send. Direct mode persists up to 100 recent threads per user alongside LangGraph checkpoints, pending approvals, redacted spans, token totals, and run ratings in SQLite, restoring the active session on reload without starting inference. **Observability** summarizes workspace feedback approval rate, model calls, and input/output tokens, and opens runs owned by the current user by ID. Click thumbs up or down to update one score per run.

For Langfuse, install the `observability` group and configure `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` and `OTEL_EXPORTER_OTLP_TRACES_HEADERS`. Set `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` on the API to synchronize scores. The optional local check below starts the Docker lab, verifies two traces in a session and reads the updated score from ClickHouse. Langfuse v4 events_only disables the public score read endpoint.

```sh
uv run --locked python -m pytest -q tests/api/test_personal.py tests/api/test_session_model.py
uv run --locked python -m scripts.langfuse_lab start --project agent-langfuse-verify --port-base 18340
uv run --locked --group observability python -m scripts.check_personal_observability --project agent-langfuse-verify --port-base 18340
uv run --locked python -m scripts.langfuse_lab stop --project agent-langfuse-verify --port-base 18340
```

Open **Gallery** in Next.js or Vue to play real conversation, workflow and A2UI runs, or to run the rendering tests. All tabs share navigation and recording controls. Find the scenario ID, **Agent state** and **Source paths** below the preview.

The **Workflow DAG** section shares scenario IDs and source paths between React Flow (Next.js) and Vue Flow (Vue and Tauri). Open [the parallel scenario](http://127.0.0.1:3000/gallery?scenario=pipeline.dag.parallel#workflow-dag) or [the Vue gallery](http://localhost:1420/gallery?scenario=pipeline.dag.parallel). In Tauri, open **Gallery** and select **Workflow**.

Use `/gallery?tab=chat#2` for chat, `/gallery?tab=workflow#2` for workflows, `/gallery?tab=a2ui#2` for A2UI or `/gallery?tab=tests#2` for tests. Existing `/gallery#2` links still open Workflow. The scenarios of a tab form one conversation. A numbered link opens it at that scenario's question, with the earlier messages above, and playing a later scenario first runs the ones that lead to it. With **Auto-play** on, selecting a scenario plays from there to the end. With it off, selecting only moves there and **Play** plays that scenario. Every tab saves actual execution events in the browser and reuses them on replay. **Download OTLP JSON** exports workflow events as span events. The [Gallery Design skill](.claude/skills/gallery-design/SKILL.md) defines the shared controls and playback behavior.

The A2UI tab shows the surfaces the agent draws with the `render_surface` and `update_surface_data` tools. Next.js renders them with `@a2ui/react` and Vue with its own renderer on `@a2ui/web_core`. The agent only gets these tools in runs created with `"surfaces": true`, which this tab sends. Other clients leave it out because they do not draw surfaces. Type into the form and press the button to see the action the renderer sends back, and watch an invalid surface get rejected.

The Tests tab replays replies that once broke (tables, lists and code, images and YouTube, unsafe HTML, the run details popup) and checks how the browser draws them. Press **Play** after changing the interface: each check turns to passed or failed, and **Agent state** holds the full report. The runs always use the offline model and a separate workspace, so they stay out of your sessions, your observability page and exported traces. The tab has its own observability panel, and **New session** clears its runs. To cover a new feature, add a scenario with its checks to `packages/api-client/gallery-tests.ts` and its fixed reply to `RENDER_REPLIES` in `core/src/agent_workbench_core/fake_llm.py`.

In the Workflow tab, select **Execute a workflow plan** to run a dependency graph via FastAPI direct mode or Aegra. The DAG shows live task status, logs, and JSON outputs. The [agent workflow plan contract](docs/agent-workflow-plan.md) describes how other agents can reuse the executor with their own task handlers.

## Production web Compose

From the repository root, build and run the Next.js standalone image and the FastAPI image in Docker Compose.

```sh
docker compose -p agent-web -f compose.web.yml up --build -d --wait
uv run python -m scripts.check_web_compose --check-restarts
```

Open [127.0.0.1:18310](http://127.0.0.1:18310). Only Next.js publishes a host port. It forwards `/api` to FastAPI on the Compose network using the runtime `AGENT_API_URL` setting. Set `WORKBENCH_WEB_PORT` to change the published port. The smoke script discovers the endpoint from `--project` and accepts `--url` for checks without service restarts. The images use the pnpm and uv lockfiles and run as non-root users. [Next.js standalone output](https://nextjs.org/docs/app/api-reference/config/next-config-js/output)

The Compose stack uses direct execution and FakeLLM, persisting SQLite state on a named volume (`orbit_state`). The smoke script verifies production assets, approval, SSE reconnection, and streamed tool calls. With `--check-restarts`, it restarts Next.js while FastAPI retains a waiting run, then stops FastAPI and checks that the page remains available, `/api/health` returns `502`, and a new run succeeds after FastAPI starts.

## Execution modes

| FastAPI setting | Execution |
| --- | --- |
| `AGENT_EXECUTION_MODE=direct` (default) | FastAPI runs the SDK graphs in process. The quick start uses this mode. |
| `AGENT_EXECUTION_MODE=aegra` | FastAPI calls the registered graphs through the LangGraph SDK. Set `AEGRA_URL` to the server URL, `AEGRA_API_KEY` when required, and `AGENT_RUN_DATABASE_URL` to share the product run store across API instances. |

Run the local Aegra lab from the repository root after `uv sync`, using Docker Compose 2.24.4 or later. The same FastAPI image connects to Aegra 0.13.3, PostgreSQL, and Redis, with FakeLLM for chat. The lab publishes only loopback endpoints and uses Aegra's `noop` auth mode.

```sh
docker compose -p agent-aegra -f compose.aegra.yml up --build -d --wait
uv run python -m scripts.check_aegra
```

The script disconnects the SSE stream at the approval checkpoint, reconnects with `Last-Event-ID`, then submits the decision while the new stream is open. It checks approval, rejection, cancellation, stable product run IDs, distinct Aegra run IDs, duplicate-decision rejection, and FakeLLM tool execution and streamed output.

FastAPI serves [port 18400](http://127.0.0.1:18400/docs) and Aegra serves [port 18426](http://127.0.0.1:18426/docs). To use the Compose API from Next.js, run `AGENT_API_URL=http://127.0.0.1:18400 pnpm dev:web`. Vue and Ink also accept `AGENT_API_URL`. To run the development API on the host against Compose Aegra, use `AGENT_EXECUTION_MODE=aegra AEGRA_URL=http://127.0.0.1:18426 pnpm dev:api`.

To switch the Compose API to direct mode, prefix the Compose `up` command with `AGENT_EXECUTION_MODE=direct`. Switching modes recreates the API container and clears its in-memory runs.

### Production web with Aegra

```sh
docker compose -p agent-aegra -f compose.aegra.yml --profile web --profile replicas up --build -d --wait
uv run python -m scripts.check_web_compose --with-aegra --check-restarts
```

Open [127.0.0.1:18410](http://127.0.0.1:18410). The test approves a waiting run through the replica while the primary API is stopped. Once the primary returns, Next.js replays the committed SSE revisions and Aegra reports one resume run. Next.js routes to the primary API in this configuration. For side-by-side lab projects, set `WORKBENCH_API_PORT`, `WORKBENCH_API_REPLICA_PORT`, `WORKBENCH_AEGRA_PORT`, and `WORKBENCH_AEGRA_WEB_PORT` at startup and pass the same `--project` name to the scripts. Restart checks discover that project's published endpoints.

### FastAPI restart and replica failover

With `AGENT_RUN_DATABASE_URL`, FastAPI stores run state and SSE revisions in PostgreSQL. Aegra stores its graph checkpoints separately in the same database. The Compose lab configures both stores. Direct mode and Aegra mode without the run database URL use in-memory product run state.

```sh
docker compose -p agent-aegra -f compose.aegra.yml --profile replicas up -d --wait
uv run python -m scripts.check_aegra_failover
```

The script restarts the primary FastAPI container after the pipeline reaches approval. In a separate check it pauses a run on [port 18400](http://127.0.0.1:18400/docs), stops the primary, and approves the run on [port 18401](http://127.0.0.1:18401/docs). It verifies that both APIs can replay the revisions after `Last-Event-ID` once the primary is back. Concurrent approvals return HTTP `202` and `409` and dispatch one Aegra resume.

#### Recovery during dispatch and execution

```sh
uv run python -m scripts.check_aegra_recovery
```

This check stops FastAPI after the approval commits but before Aegra accepts it, after Aegra accepts it but before FastAPI links the run ID, and while a linked Aegra run is active. The other replica completes each pipeline and verifies a single Aegra resume and the final SSE result.

Compose enables `AGENT_AEGRA_RECOVERY=1`. This mode uses the shared PostgreSQL database and the Aegra 0.13.3 run schema. It requires session-level PostgreSQL advisory locks on direct or session-pooled connections. The test keeps Aegra, PostgreSQL, and Redis running throughout. [Run lifecycle and state](docs/architecture.md#aegra-execution)

### Aegra and Redis restart

With the Aegra Compose lab running, execute the dependency recovery check. It stops and starts each dependency independently while leaving FastAPI and PostgreSQL running.

```sh
uv run python -m scripts.check_aegra_dependencies
```

Use `--service aegra` or `--service redis` to run one dependency, and `--phase waiting` or `--phase running` to select a pipeline state. The running case holds PostgreSQL checkpoint writes until the target container stops, so the interruption occurs during the resumed graph execution.

Use `--service postgres` to verify a saved approval checkpoint across a PostgreSQL restart. Use `--phase dispatch` to submit approvals while Aegra or Redis is stopped. Redis queue recovery can take over two minutes with the lab's default Aegra settings.

| Restarted service | Waiting for approval | Running after approval |
| --- | --- | --- |
| Aegra | Same PostgreSQL checkpoint, then approval and completion | Same Aegra run ID, one worker retry after lease expiry, 32.1 s from restart command to verification |
| Redis | Same PostgreSQL checkpoint, then approval and completion | Same Aegra run ID, zero worker retries, 3.0 s from restart command to verification |

All four cases replayed FastAPI SSE revisions `3` and `4` after `Last-Event-ID: 2` and rejected another approval with HTTP `409`. Each Aegra thread contained the initial interrupted run and a single resume run. The worker retry after the Aegra stop reused that resume run ID. The replay check covers the PostgreSQL-backed product SSE stream.

## Production

[Release and cluster rollout guide](docs/production.md) for Next.js, FastAPI and Aegra.

## Helm on kind

The [Helm chart](charts/agent/) deploys two FastAPI Pods and two Aegra Pods. They share PostgreSQL for runs, SSE events and checkpoints, and Redis for the worker queue. Each datastore has a PVC. The [kind values](charts/agent/values-kind.yaml) use local images only (`imagePullPolicy: Never`) and a nine-second worker lease.

Skip the builds if you already have these images from the current checkout. A first build may need to download base images and packages.

```sh
docker build -t jyje-agent-api:kind -f apps/api/fastapi/Dockerfile .
docker build -t agent-replica-test-aegra:local -f apps/api/aegra/Dockerfile .
```

The measured run reused the local Compose test images. If `agent-replica-test-api:local` already contains the same core and dependencies, refresh only the API source with this offline build.

```sh
printf '%s\n' 'FROM agent-replica-test-api:local' 'COPY *.py /app/apps/api/fastapi/' | docker build --network=none --pull=false -t jyje-agent-api:kind -f - apps/api/fastapi
```

Have the node and datastore images below in Docker as well. The [test](scripts/check_kind_recovery.py) blocks checkpoint writes briefly and deletes the responsible Pods. Use the dedicated cluster and names shown below.

```sh
export KUBECONFIG="$(mktemp -d)/kind.yaml"
kind create cluster --name jyje-agent-lab --image kindest/node:v1.37.0 --kubeconfig "$KUBECONFIG" --wait 100s
kind load docker-image --name jyje-agent-lab jyje-agent-api:kind agent-replica-test-aegra:local pgvector/pgvector:pg18 redis:7-alpine
helm lint charts/agent -f charts/agent/values-kind.yaml
helm upgrade --install agent charts/agent -f charts/agent/values-kind.yaml -n agent-lab --create-namespace --wait --timeout 4m
uv run python -m scripts.check_kind_recovery
```

**Single-node measurements** · kind v0.33.0, Kubernetes v1.37.0, Helm v4.3.3, Aegra 0.13.3. The workflow requires no model credentials. Times are individual observations from the end of Pod deletion to final status verification through the reconnecting API. The waiting cases check approval after replacement.

| Case | Pod loss | Outcome | SSE revisions | After deletion |
| --- | --- | --- | --- | --- |
| `waiting` | FastAPI at approval | Approved and completed | 6 → 9 | N/A |
| `waiting-worker` | Aegra at approval | Approved and completed | 6 → 9 | N/A |
| `api` | FastAPI after approval | Peer took over and completed | 6 → 9 | 0.29 s |
| `worker` | Aegra after approval | Completed after one worker retry | 6 → 10 | 9.79 s |
| `api-cancel` | Cancel after FastAPI loss | Remote interruption confirmed | 6 → 9 | 0.74 s |
| `worker-cancel` | Cancel after Aegra loss | Remote interruption confirmed | 6 → 9 | 9.47 s |

In all cases, replay from the waiting snapshot's `Last-Event-ID` had no gaps. Duplicate approval returned HTTP `409`. Each thread had one initial Aegra run and one resume run. A worker retry reused the resume ID. Cancellation requires remote confirmation. If confirmation takes long enough to return `503`, follow SSE or fetch the run for its outcome.

Use `--case worker-cancel` to isolate one check. Inspect the API with `kubectl -n agent-lab port-forward svc/agent-api 18400:8000`. Remove the entire lab with `kind delete cluster --name jyje-agent-lab`. This is a private lab with Aegra auth set to `noop`. Node loss and failover of the single PostgreSQL and Redis instances were outside the test.

### External Langfuse on kind

The optional [Helm overlay](charts/agent/values-kind-langfuse.yaml) connects the same four application Pods to Langfuse Web and AI Gateway outside the cluster. The [reproduction guide](docs/gateway-langfuse.md#external-langfuse-on-kind) covers existing endpoints, a Kubernetes Secret and a separate local Compose lab. We reused local Docker images and ran Qwen2.5-0.5B-Instruct with `llama-server` on the host.

Two chat turns shared a session and had separate traces. Each contained `POST /runs → agent.run → aegra.chat → GENERATION` with one Gateway call (3,624 and 3,647 total tokens). A workflow recorded five observations including `normalize_text` and `llm_review`, with one generation under the review step (74 total tokens). The model returned the input sentence unchanged. A separate approval workflow recorded three observations including `agent.approval` and required no model call.

| Fault injected | Time to healthy | Verified in Langfuse and the run API |
| --- | ---: | --- |
| Pause Web | 6.48 s | Approval and resume completed while paused. All three observations appeared after recovery. |
| Pause Gateway during review | 2.82 s | The same run completed with one generation. |
| Stop Gateway until retries ended | 2.92 s | Run and review reported errors with zero generations. A new submission succeeded and the failed run stayed failed. |
| Stop and restart Web | 12.18 s | The earlier workflow trace remained readable and a new chat trace arrived. |

These single-run timings include the controlled outage, from completion of pause or stop to a successful health check. They do not establish a recovery SLA or durable buffering of telemetry.

### Datastore HA and durable traces

The [HA values](charts/agent/values-ha.yaml) connect FastAPI and Aegra to stable PostgreSQL and Redis writer endpoints. The optional OTel Collector uses a persistent queue per replica to retry Langfuse delivery after an outage. The kind experiment reused the application, PostgreSQL, Redis and Langfuse images and added CloudNativePG, HAProxy and the Collector. [Setup and reproduction](docs/kind-ha.md)

| Fault | Measured failover | Workflow outcome |
| --- | ---: | --- |
| Delete PostgreSQL primary Pod with a 15 s grace period | 17.62 s | Approval, resume and SSE replay completed 6.68 s after promotion |
| Pause client commands on the Redis primary | 5.44 s | A new workflow completed while the old writer was paused. Approval, resume and SSE replay of the waiting run took 0.24 s afterward. |
| Stop Langfuse Web and replace both Collector Pods | 332.29 s to Web health | All three approval observations appeared under the original trace without duplicates |

The kind lab measures process and Pod failures on one node. Queue durability applies to application spans accepted by the Collector while its volumes remain writable and available. Redis replication is asynchronous. [Deployment limits](docs/kind-ha.md)

## Terminal

Typer runs the SDK directly. The interactive Ink TUI connects to the running FastAPI server. Set `AGENT_API_URL` to override the TUI's default `http://127.0.0.1:8000`.

```sh
uv run agent-workbench chat --provider fake "Count words in one two three"
pnpm --filter @workbench/tui start
```

## Desktop

Install the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/) and run the commands on the intended OS and CPU architecture. Stop the standalone Vue dev server before running Tauri dev, which starts Vue on the same port.

```sh
pnpm build:sidecar
pnpm --filter @workbench/tauri tauri dev
pnpm --filter @workbench/tauri tauri build
```

Check the result on the same machine. `sidecar` runs the packaged API through a FakeLLM chat, a workflow approval after a restart, and shutdown. `install` installs the DMG or NSIS bundle to a temporary folder, launches the app, waits for its local API, and checks that a forced exit leaves no process behind. Both use a temporary home folder.

```sh
uv run --group sidecar python -m scripts.check_desktop sidecar
uv run --group sidecar python -m scripts.check_desktop install
```

Next.js serves the web app. Vue and Tauri build the desktop app. CI uses standard GitHub-hosted runners and official `actions/*` actions. Standard runner minutes are free for public repositories. See [GitHub billing](https://docs.github.com/en/actions/concepts/billing-and-usage) for storage. Run the desktop workflow manually on macOS ARM64 (automatic triggers are paused while GitHub-hosted macOS runner queue timeouts are tracked in [#12](https://github.com/jyje/agent/issues/12)), and select `windows` to include Windows x64. Installers are retained for 14 days. Both passed the build, install and launch check in [GitHub Actions](https://github.com/jyje/agent/actions/runs/50560387804). Installer signing and notarization are pending. [Desktop workflow](.github/workflows/desktop.yml)

Tauri packages the Vue + Vite build from `apps/ui/vue/dist`, including the same shadcn-vue AI Elements used by Vue web. At launch, the frontend invokes the Rust `local_api` command, which starts the bundled FastAPI sidecar and returns its loopback port and per-launch token. Vue web uses the shared API through `/api`. [Tauri Vite integration](https://v2.tauri.app/start/frontend/vite/)

## Development

Run the real Rust Gateway with a deterministic upstream in Docker Compose to reproduce the three API paths and the tool and approval traces. [Compose smoke lab](docs/gateway-langfuse.md#isolated-compose-lab)

Regenerate TypeScript API types with `pnpm generate:api` after changing the HTTP schema. See the [architecture guide](docs/architecture.md) for run lifecycle, client routing, and persistence.

The README follows [centered-readme](https://github.com/jyje/skills/tree/main/centered-readme). The setup and architecture guides draw on [template-pilot-ai-python](https://github.com/jyje/template-pilot-ai-python). The logo comes from [jyje/image-system](https://github.com/jyje/image-system/tree/main/assets/brand).

## Repository workflow

Agent skills live in `.claude/skills`, and `.agents` links to the same folder. [Git Commit Helper](.claude/skills/git-commit-helper/SKILL.md) splits changes by concern and writes gitmoji commit messages. [centered-readme](.claude/skills/centered-readme/SKILL.md) and [python-lint](.claude/skills/python-lint/SKILL.md) come from [jyje/skills](https://github.com/jyje/skills). Other files in `.claude` stay local.
