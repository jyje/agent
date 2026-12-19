# Langfuse Gateway and OpenTelemetry scenario

[English](gateway-langfuse.md) / [한국어](gateway-langfuse-ko.md) / [Roadmap](roadmap.md)

## API compatibility

Langfuse AI Gateway is a standalone, stateless Rust service that forwards native OpenAI and Anthropic requests and sends model observations to Langfuse Web. A deployment can route through model connections or virtual models. Langfuse uses the requested API format when choosing a compatible upstream. LiteLLM also translates requests between formats where its adapters support translation. The products overlap on the three chat interfaces this template uses, while their overall API and upstream coverage differ. [Langfuse Gateway concepts](https://langfuse.com/docs/gateway/concepts) · [Rust Gateway source](https://github.com/langfuse/langfuse/tree/main/ai-gateway) · [LiteLLM endpoints](https://docs.litellm.ai/docs/supported_endpoints)

| Namespace | Supported paths relative to the namespace | Gateway authentication |
| --- | --- | --- |
| `/openai/v1` | `GET /models`, `POST /chat/completions`, `/responses`, `/responses/compact`, `/decisions`, `/embeddings` | Bearer gateway key |
| `/anthropic/v1` | `GET /models`, `POST /messages`, `/messages/count_tokens` | Gateway key in `x-api-key` or Bearer auth |

Realtime and WebSocket routes are outside the current REST surface. The Gateway requests usage in streamed Chat Completions, so the SDK must accept a final usage chunk with no choices. Check the available model ID per namespace and use `<connection>:<model>` or `route:<slug>` as configured. The existing Codex subscription adapter keeps its own OAuth path. Codex clients pointed at Gateway Responses use a gateway key and a configured upstream connection. [REST API](https://langfuse.com/docs/gateway/features/rest-api) · [Provider and model IDs](https://langfuse.com/docs/gateway/features/models)

## Verification scenario

1. **Inference.** A web, TUI, or desktop user starts a Deep Agents chat. FastAPI invokes the Python SDK. Configure one of the existing gateway adapters with the Langfuse URL and a gateway key as shown below. A tool-enabled model generates a tool call, the agent executes `count_words`, and the client receives the final answer over SSE. Verify Chat Completions, Responses, and Messages independently. All three were [measured](provider-measurements.md#local-langfuse-ai-gateway-and-otel) against the actual Rust Gateway in Compose with a deterministic upstream.
2. **Tracing.** FastAPI request and agent-run spans are implemented. The chat run records `tool.count_words` under the run span. A resumed pipeline creates `agent.approval` under its original run span. Export application spans over OTLP/HTTP to Langfuse Web at `/api/public/otel/v1/traces`. Send the active W3C `traceparent` to the Gateway and target the same Langfuse project, so the gateway's model observation appears under the application span. Use the gateway as the source of model observations on gateway-routed calls. Verify one observation per actual model call and keep `USAGE` capture for the initial scenario.
3. **Operational signals.** Langfuse accepts OTLP traces, including span events. Route infrastructure logs and metrics through an OpenTelemetry Collector to a backend that ingests those signals. Use project ingestion credentials for OTLP and a gateway key for inference.

[OTLP exporter configuration](https://langfuse.com/integrations/native/opentelemetry) · [Trace correlation and capture modes](https://langfuse.com/docs/gateway/features/tracing) · [OTLP signal support](https://langfuse.com/faq/all/opentelemetry-logs-metrics-span-links)

| Protocol | Template settings |
| --- | --- |
| OpenAI Chat Completions | `LLM_PROVIDER=openai-compatible`, `LLM_BASE_URL=<gateway-origin>/openai/v1`, `LLM_OPENAI_API=chat-completions` |
| OpenAI Responses | Same OpenAI-compatible provider and base URL, with `LLM_OPENAI_API=responses` |
| Anthropic Messages | `LLM_PROVIDER=anthropic-compatible`, `LLM_BASE_URL=<gateway-origin>/anthropic`. The SDK appends `/v1/messages`. |

Set `LLM_MODEL` to the configured model ID and `LLM_API_KEY` to the assigned gateway key. The Anthropic adapter also accepts `LLM_AUTH_TOKEN` for Bearer auth.

## Test sequence diagrams

### Chat and tool execution

The probe repeats this sequence for OpenAI Chat Completions, OpenAI Responses, and Anthropic Messages. The HTTP fixture emits SSE frames in the selected format. It requests the word-count tool when the request includes tools and carries no tool result. When the next request includes a tool result, it emits the fixed answer `3` and fixture token usage.

```mermaid
sequenceDiagram
    participant Probe as Smoke probe
    participant API as FastAPI / Deep Agents
    participant Gateway as Langfuse Rust Gateway
    participant Model as Local HTTP model fixture
    participant Web as Langfuse Web

    Probe->>API: POST /runs with traceparent
    API-->>Probe: 202 Accepted and run ID
    Probe->>API: GET /runs/{id}/events
    API->>Gateway: Model call 1 with agent.run traceparent
    Gateway->>Model: Forward the provider-formatted request
    Model-->>Gateway: SSE tool call for count_words
    Gateway-->>API: Forward tool-call SSE
    Gateway-->>Web: Record model observation 1

    API->>API: Run count_words and record tool.count_words
    API->>Gateway: Model call 2 with tool result and traceparent
    Gateway->>Model: Forward the request with the tool result
    Model-->>Gateway: SSE answer 3 and fixture token usage
    Gateway-->>API: Forward answer SSE
    Gateway-->>Web: Record model observation 2
    API-->>Probe: SSE result 3 and completed status
    API-->>Web: Export request, run, and tool spans over OTLP/HTTP

    Probe->>Web: Query observations by traceId
    Web-->>Probe: One tool span and two model observations under agent.run
```

### Pipeline approval

This is a separate run. The approval request carries no original trace header. FastAPI restores the context it saved for that run.

```mermaid
sequenceDiagram
    participant Probe as Smoke probe
    participant API as FastAPI / LangGraph
    participant Web as Langfuse Web

    Probe->>API: POST /runs for a pipeline with traceparent
    API-->>Probe: 202 Accepted and run ID
    API->>API: Draft one two and wait for approval
    Probe->>API: GET /runs/{id}
    API-->>Probe: waiting with draft
    Probe->>API: POST /runs/{id}/resume with approved=true
    API->>API: Restore run context and record agent.approval
    Probe->>API: GET /runs/{id}/events
    API-->>Probe: SSE result one two and completed status
    API-->>Web: Export request, run, and approval spans over OTLP/HTTP
    Probe->>Web: Query observations by the original traceId
    Web-->>Probe: agent.approval is a child of the original agent.run
```

## Self-hosting

The Gateway ships as `langfuse/ai-gateway` and depends on Langfuse Web for resolving keys and ingesting observations. Self-hosting requires the Langfuse v4 data model and matching Web and Gateway releases, with a documented baseline of v4.75.0. Use a supported chart release or Compose configuration and provision Gateway TLS at the ingress. The [kind experiment](#external-langfuse-on-kind) verifies live inference and service recovery with an external Langfuse installation. [Self-hosted AI Gateway](https://langfuse.com/self-hosting/configuration/ai-gateway) · [Langfuse Helm deployment](https://langfuse.com/self-hosting/deployment/kubernetes-helm#ai-gateway)

## Isolated Compose lab

Use macOS or Linux with Docker Compose 2.24.4 or later and OpenSSL. The repository overlay adds a deterministic model upstream to the official Compose setup and pins Langfuse to 4.97.0. The upstream emits the three provider-specific SSE formats over HTTP. The SDK's `LLM_PROVIDER=fake` instead generates responses in process, so it follows a different execution path from this Gateway lab.

```sh
uv run --group observability python -m scripts.langfuse_lab run
```

`run` starts Compose, initializes a disposable organization, models and key, and runs the smoke test. Use `start` to provision, `test` to recheck a running lab, or `stop` to stop the containers and retain their data. Local [Langfuse Web](http://localhost:18320) login values are in `.langfuse-lab/.env` as `LANGFUSE_INIT_USER_EMAIL` and `LANGFUSE_INIT_USER_PASSWORD`. Gateway uses port 18321 and object storage uses 18322. All published ports are loopback-only.

Run the same checks from the deployment FastAPI image on a separate Compose project and three consecutive ports.

```sh
docker compose -p agent-web -f compose.web.yml build api
uv run --group observability python -m scripts.langfuse_lab run --project agent-langfuse-verify --port-base 18620 --container-api
```

The named lab keeps credentials under `.langfuse-lab/agent-langfuse-verify/` and stores data in its own Compose volumes. The probe starts temporary FastAPI containers on the lab network and verifies all three Gateway routes and the run, tool, and approval spans through the same public Langfuse API. `start` reuses a valid cached Gateway key and replaces it if the Gateway rejects it. Pass the same project and base port to `test` and `stop`.

For an existing deployment, use the probe directly.

## Reproduce the smoke test

The official Compose launch needs Web, Worker, Gateway, PostgreSQL, ClickHouse, Redis, and object storage. With an existing Langfuse deployment and Gateway, only the application and the probe need to run locally. The local Compose lab added a deterministic model fixture and published ports on loopback.

Choose the same project as the Gateway ingestion destination, register OpenAI and Anthropic connections, and create a Gateway key. Set these environment variables in the shell before running the probe.

- `LANGFUSE_GATEWAY_KEY` for inference
- `LANGFUSE_PROJECT_ID`, `LANGFUSE_PUBLIC_KEY`, and `LANGFUSE_SECRET_KEY` for the same project

Use the command below on macOS or Linux. Substitute your origins and model IDs. A live model configuration will perform actual inference.

```sh
uv run --group observability python -m scripts.check_langfuse_gateway \
  --web http://127.0.0.1:18300 --gateway http://127.0.0.1:18301 \
  --openai-model fixture-openai:gpt-4.1-mini \
  --anthropic-model fixture-anthropic:claude-sonnet-4-6
```

To enable export in the regular FastAPI process, install the `observability` uv group, set `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` and `OTEL_EXPORTER_OTLP_TRACES_HEADERS`, and set `AGENT_FORWARD_TRACE_CONTEXT=1` for compatible model calls. The smoke test configures these automatically. [Langfuse OTLP header format](https://langfuse.com/integrations/native/opentelemetry)

## External Langfuse on kind

The [chart](../charts/agent/values.yaml) defaults to `langfuse.enabled: false`. To connect an existing installation, set it to `true` and provide `webUrl`, `gatewayUrl`, `projectId`, `model` (connection-qualified) and `existingSecret` under `langfuse`. Use HTTPS origins reachable from the Pods, without API path suffixes. The chart appends `/api/public/otel/v1/traces` to Web and `/openai/v1` to Gateway. `api` accepts `chat-completions` (tested here) or `responses`.

Create the Secret in the release namespace. Both deployments use `LANGFUSE_SECRET_KEY` for OTLP. FastAPI also reads `LANGFUSE_PUBLIC_KEY` for scores. Only Aegra receives `LANGFUSE_GATEWAY_KEY` for inference. Use a key scoped to the same project and permitted model. Keep values files free of credentials and restart both deployments after key rotation.

### Reproduce the local experiment

1. Follow [Helm on kind](../README.md#helm-on-kind) through installation. Keep the dedicated cluster and `KUBECONFIG`. Use images built from this checkout, including the Aegra worker tracing code. The measured run reused cached application layers with updated Python sources. Langfuse 4.97.0 runs in a separate Compose project on the same Mac. Both kind Pods and Compose must reach loopback services through `host.docker.internal` (tested with OrbStack).
2. Start [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) with `llama-server` in a separate terminal. The first run downloads the weights separately from the Docker images. The command checks the exact file used in the experiment.

```sh
model=/tmp/jyje-agent-qwen-0.5b-q4km.gguf
test -s "$model" || curl -fL -o "$model" https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf
echo "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db  $model" | shasum -a 256 -c - &&
llama-server -m "$model" --host 127.0.0.1 --port 18368 --alias qwen2.5-0.5b-instruct -c 8192 -np 1 --temp 0 -n 96
```

3. Run the [probe](../scripts/check_kind_langfuse.py) from the repository root. `setup` uses `--pull never`. Cache the seven images from the [official Compose file](https://github.com/langfuse/langfuse/blob/v4.97.0/docker-compose.yml) first, with Web, Worker and Gateway tagged `4.97.0`. The script reads the cached Compose file or downloads it once. It creates the `agent-kind-langfuse` project, an OpenAI-compatible connection to port 18368, a usage-only Gateway key and the `agent-langfuse` Kubernetes Secret. The model fixture stays off. The [overlay](../charts/agent/values-kind-langfuse.yaml) uses ports 18360 and 18361. Object storage uses 18362.

```sh
kubectl --context kind-jyje-agent-lab -n agent-lab get pods
docker tag jyje-agent-api:kind jyje-agent-api:kind-lf
docker tag agent-replica-test-aegra:local jyje-agent-aegra:kind-lf
kind load docker-image --name jyje-agent-lab jyje-agent-api:kind-lf jyje-agent-aegra:kind-lf
uv run python -m scripts.check_kind_langfuse setup
helm upgrade --install agent charts/agent --kube-context kind-jyje-agent-lab -n agent-lab \
  -f charts/agent/values-kind.yaml -f charts/agent/values-kind-langfuse.yaml --wait --timeout 4m
uv run python -m scripts.check_kind_langfuse check
uv run python -m scripts.check_kind_langfuse recover
```

`check` reads SSE results and queries Langfuse observations by trace ID. It checks parent IDs, session identity, the Gateway service and positive output usage. The approval example resumes without resending the original trace header. `recover` pauses and then stops individual lab containers, restoring each before the next case. See [observed outcomes](../README.md#external-langfuse-on-kind). Short interruptions can fit in the in-memory OTLP queue. Longer outages or process loss can drop spans.

Open [Langfuse Web](http://localhost:18360) and search Agent Traces for a printed trace ID. Local login variables `LANGFUSE_INIT_USER_EMAIL` and `LANGFUSE_INIT_USER_PASSWORD` are in `.langfuse-lab/agent-kind-langfuse/.env`. Keep this directory private. To return to FakeLLM, run the following before deleting the cluster, then stop `llama-server` with Ctrl+C. Compose retains its volumes and the lab retains its keys.

```sh
helm upgrade agent charts/agent --kube-context kind-jyje-agent-lab -n agent-lab \
  --reset-values -f charts/agent/values-kind.yaml --wait --timeout 4m
uv run python -m scripts.check_kind_langfuse stop
```
