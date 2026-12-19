# Langfuse Gateway와 OpenTelemetry 시나리오

[English](gateway-langfuse.md) / [한국어](gateway-langfuse-ko.md) / [로드맵](roadmap-ko.md)

## API 호환 범위

Langfuse AI Gateway는 OpenAI와 Anthropic 요청을 해당 형식으로 전달하고, 모델 호출의 관측 데이터를 Langfuse Web에 보내는 별도 무상태 Rust 서비스입니다. 공급자 연결과 가상 모델을 설정할 수 있으며, 요청 형식을 지원하는 업스트림으로 라우팅합니다. LiteLLM은 지원하는 어댑터 사이에서 API 형식 변환도 수행합니다. 두 제품은 이 템플릿이 사용하는 세 가지 대화 API에서 겹치며, 전체 API와 업스트림의 범위는 서로 다릅니다. [Langfuse Gateway 개념](https://langfuse.com/docs/gateway/concepts) · [Rust Gateway 소스](https://github.com/langfuse/langfuse/tree/main/ai-gateway) · [LiteLLM 엔드포인트](https://docs.litellm.ai/docs/supported_endpoints)

| 네임스페이스 | 하위 경로 | Gateway 인증 |
| --- | --- | --- |
| `/openai/v1` | `GET /models`, `POST /chat/completions`, `/responses`, `/responses/compact`, `/decisions`, `/embeddings` | Bearer Gateway 키 |
| `/anthropic/v1` | `GET /models`, `POST /messages`, `/messages/count_tokens` | `x-api-key` 또는 Bearer Gateway 키 |

Realtime과 WebSocket은 현재 REST 범위에서 제외됩니다. Chat Completions 스트리밍에서는 Gateway가 사용량을 요청하므로 마지막에 `choices`가 비어 있는 사용량 청크가 올 수 있습니다. 네임스페이스별 모델 목록을 확인하고 설정에 따라 `<connection>:<model>` 또는 `route:<slug>`를 사용합니다. 기존 Codex 구독 어댑터는 자체 OAuth 경로를 유지합니다. Gateway의 Responses를 사용하는 Codex 클라이언트는 Gateway 키와 등록된 업스트림 연결을 사용합니다. [REST API](https://langfuse.com/docs/gateway/features/rest-api) · [공급자와 모델 ID](https://langfuse.com/docs/gateway/features/models)

## 검증 시나리오

1. **추론.** 웹, TUI 또는 데스크톱에서 대화를 시작하면 FastAPI가 Python SDK의 Deep Agents를 호출합니다. 아래 설정으로 기존 호환 어댑터를 Langfuse Gateway에 연결합니다. 모델이 `count_words`를 요청하면 에이전트가 도구를 실행하고 최종 답을 SSE로 반환합니다. Chat Completions, Responses, Messages 각각에서 도구 호출과 스트리밍을 검증합니다. Compose의 실제 Rust Gateway와 테스트 업스트림으로 세 경로를 [실측](provider-measurements.md#local-langfuse-ai-gateway-and-otel)했습니다.
2. **트레이싱.** 현재 FastAPI 요청과 에이전트 실행 스팬을 기록합니다. 도구를 실행하면 `tool.count_words` 관측이 대화 실행 아래에 생성되고, 파이프라인 재개 요청에는 최초 실행 트레이스에 연결된 `agent.approval` 스팬이 생성됩니다. 앱 스팬은 OTLP/HTTP로 Langfuse Web의 `/api/public/otel/v1/traces`에 보냅니다. 활성 W3C `traceparent`를 Gateway 요청에 전달하고 같은 Langfuse 프로젝트를 사용해 모델 관측을 앱 스팬 아래에 연결합니다. Gateway를 거친 모델 요청은 Gateway에서 기록하고, 호출당 관측이 한 건인지 검증합니다. 초기 시나리오는 프롬프트와 출력을 저장하지 않는 `USAGE` 모드를 사용합니다.
3. **운영 신호.** Langfuse는 스팬 이벤트를 포함한 OTLP 트레이스를 받습니다. 인프라 로그와 메트릭은 OpenTelemetry Collector에서 해당 신호를 수집하는 백엔드로 보냅니다. OTLP 수집에는 프로젝트 수집 자격 증명을, 추론에는 Gateway 키를 사용합니다.

[OTLP 설정](https://langfuse.com/integrations/native/opentelemetry) · [트레이스 연결과 수집 모드](https://langfuse.com/docs/gateway/features/tracing) · [지원 OTLP 신호](https://langfuse.com/faq/all/opentelemetry-logs-metrics-span-links)

| 프로토콜 | 템플릿 설정 |
| --- | --- |
| OpenAI Chat Completions | `LLM_PROVIDER=openai-compatible`, `LLM_BASE_URL=<gateway-origin>/openai/v1`, `LLM_OPENAI_API=chat-completions` |
| OpenAI Responses | 위와 같은 공급자와 주소에 `LLM_OPENAI_API=responses`를 설정합니다. |
| Anthropic Messages | `LLM_PROVIDER=anthropic-compatible`, `LLM_BASE_URL=<gateway-origin>/anthropic`. SDK가 `/v1/messages`를 추가합니다. |

`LLM_MODEL`은 Gateway에 등록한 모델 ID, `LLM_API_KEY`는 발급받은 Gateway 키로 설정합니다. Anthropic 어댑터에서 Bearer 인증을 쓰려면 `LLM_AUTH_TOKEN`을 사용할 수 있습니다.

## 테스트 시퀀스 다이어그램

### 대화와 도구 실행

OpenAI Chat Completions, OpenAI Responses, Anthropic Messages에서 각각 같은 흐름을 실행합니다. 테스트 서버는 선택된 프로토콜 형식으로 SSE 프레임을 보냅니다. 요청에 도구가 등록돼 있고 도구 결과가 아직 없으면 단어 수 도구를 요청합니다. 다음 요청에 도구 결과가 들어오면 고정 응답 `3`과 테스트용 토큰 사용량을 반환합니다.

```mermaid
sequenceDiagram
    participant Probe as 스모크 테스트
    participant API as FastAPI / Deep Agents
    participant Gateway as Langfuse Rust Gateway
    participant Model as 로컬 HTTP 테스트 모델
    participant Web as Langfuse Web

    Probe->>API: POST /runs와 traceparent
    API-->>Probe: 202 응답과 실행 ID
    Probe->>API: GET /runs/{id}/events
    API->>Gateway: 모델 호출 1과 agent.run의 traceparent
    Gateway->>Model: 공급자 형식으로 요청 전달
    Model-->>Gateway: count_words 도구 호출 SSE
    Gateway-->>API: 도구 호출 SSE 전달
    Gateway-->>Web: 모델 관측 1 기록

    API->>API: count_words 실행 및 tool.count_words 기록
    API->>Gateway: 모델 호출 2와 도구 결과, traceparent
    Gateway->>Model: 도구 결과를 포함한 요청 전달
    Model-->>Gateway: 최종 답 3과 테스트용 토큰 사용량 SSE
    Gateway-->>API: 최종 응답 SSE 전달
    Gateway-->>Web: 모델 관측 2 기록
    API-->>Probe: SSE 결과 3과 completed 상태
    API-->>Web: 요청·실행·도구 스팬을 OTLP/HTTP로 전송

    Probe->>Web: traceId로 관측 조회
    Web-->>Probe: agent.run 아래 도구 스팬 1개와 모델 관측 2개 확인
```

### 파이프라인 승인

대화와 별개인 파이프라인 실행입니다. 승인 요청에 최초 트레이스 헤더를 전달하지 않아도 FastAPI가 해당 실행에 저장한 컨텍스트를 복원합니다.

```mermaid
sequenceDiagram
    participant Probe as 스모크 테스트
    participant API as FastAPI / LangGraph
    participant Web as Langfuse Web

    Probe->>API: POST /runs에 파이프라인 입력과 traceparent 전달
    API-->>Probe: 202 응답과 실행 ID
    API->>API: 초안 one two 생성 후 승인 대기
    Probe->>API: GET /runs/{id}
    API-->>Probe: waiting 상태와 초안
    Probe->>API: POST /runs/{id}/resume에 approved=true 전달
    API->>API: 실행 컨텍스트 복원 및 agent.approval 기록
    Probe->>API: GET /runs/{id}/events
    API-->>Probe: SSE 결과 one two와 completed 상태
    API-->>Web: 요청·실행·승인 스팬을 OTLP/HTTP로 전송
    Probe->>Web: 최초 traceId로 관측 조회
    Web-->>Probe: agent.approval이 최초 agent.run의 자식인지 확인
```

## 자체 호스팅

`langfuse/ai-gateway` 컨테이너는 키 확인과 모델 관측 수집을 위해 Langfuse Web에 연결합니다. 자체 호스팅은 Langfuse v4 데이터 모델과 동일 버전의 Web·Gateway가 필요하며, 공식 최소 버전은 v4.75.0입니다. 지원하는 Helm 차트 또는 Compose 구성을 사용하고 인그레스에서 TLS를 설정합니다. [외부 Langfuse를 연결한 kind 실험](#kind에서-외부-langfuse-연동)에서 실제 추론과 서비스별 장애 복구를 검증했습니다. [자체 호스팅 가이드](https://langfuse.com/self-hosting/configuration/ai-gateway) · [Langfuse Helm 배포](https://langfuse.com/self-hosting/deployment/kubernetes-helm#ai-gateway)

## 격리된 Compose 랩

Docker Compose 2.24.4 이상과 OpenSSL이 있는 macOS 또는 Linux에서 실행합니다. 레포의 오버레이가 Langfuse 공식 Compose와 이미지를 4.97.0으로 고정하고, 가짜 모델 서버 하나를 추가합니다. 모델 서버는 컨테이너 내부에서 세 프로토콜의 SSE 프레임을 반환합니다. SDK의 `LLM_PROVIDER=fake`는 SDK 내부에서 응답을 생성하므로 Gateway를 검증하는 이 랩과는 실행 경로가 다릅니다.

```sh
uv run --group observability python -m scripts.langfuse_lab run
```

`run`은 Compose 시작, 임시 테스트 조직·모델·키 구성, 실측을 수행합니다. `start`는 시작과 구성만, `test`는 실행 중인 랩을 재검증합니다. `stop`은 테스트 컨테이너를 중지하고 데이터를 보존합니다. [Langfuse Web](http://localhost:18320) 로그인 값은 `.langfuse-lab/.env`의 `LANGFUSE_INIT_USER_EMAIL`과 `LANGFUSE_INIT_USER_PASSWORD`에 로컬 생성됩니다. Gateway는 18321, 오브젝트 스토리지는 18322이며 세 포트는 루프백에만 열립니다.

별도 Compose 프로젝트와 연속된 포트 3개를 사용해 배포용 FastAPI 이미지에서도 같은 검증을 실행할 수 있습니다.

```sh
docker compose -p agent-web -f compose.web.yml build api
uv run --group observability python -m scripts.langfuse_lab run --project agent-langfuse-verify --port-base 18620 --container-api
```

별도 랩은 `.langfuse-lab/agent-langfuse-verify/`에 자격 증명을 저장하고 자체 Compose 볼륨을 사용합니다. 프로브는 랩 네트워크에서 임시 FastAPI 컨테이너를 실행하며, Langfuse 공개 API로 Gateway 세 경로와 실행·도구·승인 스팬을 확인합니다. `start`는 저장된 Gateway 키가 유효하면 재사용하고, Gateway가 키를 거절하면 새 키를 발급합니다. `test`와 `stop`에도 같은 프로젝트와 시작 포트를 지정합니다.

아래는 이미 배포된 Gateway에서 스모크 테스트만 실행하는 방법입니다.

## 재현 방법

공식 Compose에서는 Web·Worker·Gateway·PostgreSQL·ClickHouse·Redis·오브젝트 스토리지가 필요합니다. 계정이 준비된 Langfuse Cloud 또는 기존 인스턴스가 있다면 앱과 스모크 테스트만 로컬에서 실행할 수 있습니다. 이번 로컬 테스트에선 Compose에 가짜 모델 서버 하나를 추가했고 포트를 루프백에만 열었습니다.

Langfuse에서 같은 프로젝트를 Gateway 수집 대상으로 선택하고, OpenAI 및 Anthropic 연결과 Gateway 키를 만듭니다. 다음 환경 변수는 실행 전에 셸에 설정합니다.

- `LANGFUSE_GATEWAY_KEY`는 추론용 키입니다.
- `LANGFUSE_PROJECT_ID`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`는 동일 프로젝트의 수집·조회용 설정입니다.

macOS 또는 Linux에서 아래 명령을 실행합니다. 주소와 모델 ID는 자신의 구성에 맞게 바꿉니다. 테스트는 실제 모델을 연결할 경우 추론을 요청합니다.

```sh
uv run --group observability python -m scripts.check_langfuse_gateway \
  --web http://127.0.0.1:18300 --gateway http://127.0.0.1:18301 \
  --openai-model fixture-openai:gpt-4.1-mini \
  --anthropic-model fixture-anthropic:claude-sonnet-4-6
```

일반 FastAPI 프로세스에 적용하려면 uv의 `observability` 그룹을 설치하고 `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`와 `OTEL_EXPORTER_OTLP_TRACES_HEADERS`를 설정합니다. 호환 모델 요청의 트레이스 전달은 `AGENT_FORWARD_TRACE_CONTEXT=1`로 켭니다. 위 스모크 스크립트가 이 설정을 구성합니다. [Langfuse OTLP 헤더 형식](https://langfuse.com/integrations/native/opentelemetry)

## kind에서 외부 Langfuse 연동

[차트](../charts/agent/values.yaml)의 기본값은 `langfuse.enabled: false`입니다. 기존 설치에 연결하려면 이 값을 `true`로 바꾸고 `langfuse` 아래에 `webUrl`, `gatewayUrl`, `projectId`, `model`(연결 이름 포함), `existingSecret`을 지정하세요. 두 URL은 Pod에서 접근 가능한 HTTPS 주소로 설정하고 API 경로는 생략합니다. 차트가 Web에는 `/api/public/otel/v1/traces`, Gateway에는 `/openai/v1`을 붙입니다. `api`는 `chat-completions`와 `responses`를 지원하며 이번 kind 실측에는 전자를 사용했습니다.

릴리스와 같은 네임스페이스에 Secret을 만듭니다. FastAPI와 Aegra 모두 OTLP 전송에 `LANGFUSE_SECRET_KEY`를 사용합니다. FastAPI는 점수 연동에 `LANGFUSE_PUBLIC_KEY`를 사용하고, 추론용 `LANGFUSE_GATEWAY_KEY`는 Aegra만 받습니다. 같은 프로젝트에서 해당 모델 호출을 허용한 키를 사용하세요. 키는 values 파일에 넣지 않고, 교체 후 두 Deployment를 재시작합니다.

### 로컬 실험 재현

1. [kind에서 Helm 검증](../README-ko.md#kind에서-helm-검증)의 설치 단계까지 진행하고 전용 클러스터와 `KUBECONFIG`를 유지합니다. Aegra 워커 추적 코드를 포함한 현재 소스의 이미지가 필요합니다. 실측에서는 기존 이미지의 Python 소스 레이어만 갱신했습니다. Langfuse 4.97.0은 같은 Mac에서 별도 Compose 프로젝트로 실행합니다. kind Pod와 Compose 컨테이너 모두 `host.docker.internal`로 호스트 루프백에 접근할 수 있어야 합니다. 실측 환경은 OrbStack입니다.
2. 별도 터미널에서 `llama-server`로 [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF)를 실행합니다. 처음에는 Docker 이미지와 별도로 모델 가중치를 다운로드합니다. 아래 명령은 실측에 사용한 파일의 체크섬을 확인합니다.

```sh
model=/tmp/jyje-agent-qwen-0.5b-q4km.gguf
test -s "$model" || curl -fL -o "$model" https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf
echo "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db  $model" | shasum -a 256 -c - &&
llama-server -m "$model" --host 127.0.0.1 --port 18368 --alias qwen2.5-0.5b-instruct -c 8192 -np 1 --temp 0 -n 96
```

3. 저장소 루트에서 [검증 스크립트](../scripts/check_kind_langfuse.py)를 실행합니다. `setup`은 `--pull never`를 사용하므로 [공식 Compose 파일](https://github.com/langfuse/langfuse/blob/v4.97.0/docker-compose.yml)의 이미지 7개를 미리 준비하세요. Web·Worker·Gateway 태그는 `4.97.0`입니다. Compose 파일은 캐시가 없으면 한 번 다운로드합니다. 스크립트는 `agent-kind-langfuse` 프로젝트, 18368 포트로 연결하는 OpenAI 호환 모델, 사용량만 수집하는 Gateway 키, Kubernetes Secret `agent-langfuse`를 구성합니다. 모의 응답 서버는 실행하지 않습니다. [추가 설정](../charts/agent/values-kind-langfuse.yaml)은 Web 18360, Gateway 18361 포트를 사용합니다. 오브젝트 스토리지는 18362 포트를 사용합니다.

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

`check`는 SSE로 실행 결과를 읽고 트레이스 ID로 Langfuse 관측을 조회합니다. 부모 ID와 세션, Gateway 서비스 이름, 실제 출력 토큰 사용량을 검사합니다. 승인 예제는 최초 추적 헤더를 다시 보내지 않고 재개합니다. `recover`는 실험용 컨테이너를 하나씩 일시정지하거나 종료하고 각 실험이 끝날 때 복구합니다. [장애별 실측 결과](../README-ko.md#kind에서-외부-langfuse-연동)를 참고하세요. 짧은 중단은 OTLP 메모리 큐가 흡수할 수 있지만 장기 장애나 프로세스 종료 시 스팬이 유실될 수 있습니다.

[Langfuse Web](http://localhost:18360)의 Agent Traces에서 출력된 트레이스 ID를 검색하세요. 로그인 정보는 `.langfuse-lab/agent-kind-langfuse/.env`의 `LANGFUSE_INIT_USER_EMAIL`, `LANGFUSE_INIT_USER_PASSWORD`에 있습니다. 이 디렉터리는 비공개로 유지하세요. FakeLLM으로 복귀하려면 클러스터를 삭제하기 전에 아래 명령을 실행하고 `llama-server`를 Ctrl+C로 중지하세요. Compose 볼륨과 실험용 키는 유지됩니다.

```sh
helm upgrade agent charts/agent --kube-context kind-jyje-agent-lab -n agent-lab \
  --reset-values -f charts/agent/values-kind.yaml --wait --timeout 4m
uv run python -m scripts.check_kind_langfuse stop
```
