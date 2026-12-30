# 로드맵과 저장소 구성

[English](roadmap.md) / [한국어](roadmap-ko.md) / [홈](../README-ko.md)

## 장기 보안 과제

[이슈 #4](https://github.com/jyje/agent/issues/4)에서 Next.js와 Vue/Tauri의 Zod 보안 경고를 추적합니다. 현재 A2UI는 Zod 3에 의존합니다. 경고를 열린 상태로 유지하고 입력 크기 제한을 검토한 뒤 패치 버전에서 스키마 처리와 리플레이를 검증합니다.

## 코드 배치 기준

| 경로 | 역할 | 검증 |
| --- | --- | --- |
| `core/` | 공개 Python SDK, 공급자 팩토리, 에이전트, 도구, 그래프 | `tests/core/`에서 모델 동작과 프레임워크 시나리오 검증 |
| `apps/api/fastapi/` | HTTP 계약, 실행 수명, SSE, 데스크톱 사이드카 진입점 | `tests/api/`에서 ASGI 응답과 이벤트 검증 |
| `apps/cli/` | SDK를 직접 호출하는 Typer 앱. | `tests/cli/`에서 명령, 출력, 종료 코드, 승인 입력 검증 |
| `apps/ui/` | HTTP 계약을 사용하는 Next.js, Vue, Tauri, Ink TUI | 빌드와 화면별 대표 워크플로 검증 |
| `examples/` | 실행 가능한 LangChain·LangGraph·Deep Agents·A2UI 단건 예제 | FakeLLM으로 스트리밍과 일반 응답 예제 검증. A2UI는 서피스 검증과 액션 왕복 검증 |
| `notebooks/` | 셀 단위로 실험하고 결과를 설명하는 개발자용 노트북 | 빈 커널에서 셀 실행 검증 |
| `scripts/` | OpenAPI 생성, 사이드카 패키징 같은 저장소 개발 작업 | 생성 파일 또는 빌드 산출물 검증 |

기능 자체는 SDK 테스트에서 검증하고, API와 CLI 테스트는 각 입출력 계약을 검증합니다. 웹과 데스크톱에서는 화면마다 대표 흐름을 검증합니다. 노트북에서 기능의 사용법을 보여주고, 유지해야 할 계약은 pytest에서 검사합니다. 실제 공급자 호출은 자격 증명이 있는 별도 검증으로 둡니다.

## 진행 상태

- [x] Python SDK를 구성하고, 웹과 데스크톱 API에서 LangGraph 파이프라인과 Deep Agents 대화 실행 경로를 마련했습니다.
- [x] 정규식 패턴, 도구 호출, 스트리밍·일반 응답을 제공하는 FakeLLM과 프레임워크별 단건 예제를 추가했습니다.
- [x] NVIDIA NIM, Codex 구독, LiteLLM Proxy, OpenRouter, OpenAI API 연결 경로를 추가했습니다. 오프라인에서 어댑터 생성 또는 팩토리 연결을 검증합니다.
- [x] Typer 대화·파이프라인 명령, 실행 가능한 노트북, 경계별 pytest 구조를 추가했습니다.
- [x] 실제 Codex 구독 호출과 결정론적 업스트림을 사용한 LiteLLM 세 경로를 검증했습니다. [실측 결과](provider-measurements.md)
- [x] 로컬 Codex 기기 로그인을 저장하고 Next.js와 Vue에서 새로고침 후 선택한 모델 권한을 다시 확인합니다. 연결할 때 추론은 실행하지 않습니다.
- [x] 관측성 패널에서 세션별 트레이스, 계층형 스팬, 모델 호출과 사용자 평가를 확인합니다. 실행 중인 트레이스를 자동으로 갱신합니다.
- [x] 직접 모드에서 API 재시작 후에도 대화, 승인 대기 상태와 관측 기록을 복구하고 사용자별 접근을 분리합니다.
- [x] GitHub Copilot 기기 로그인, 저장된 로그인 복원, 모델 목록을 검증했습니다. SDK와 맞지 않는 Copilot CLI는 연결할 때 안내합니다.
- [x] 고정된 SDK에 맞는 런타임으로 GitHub Copilot 실제 추론, 도구 호출, 워크플로우 승인을 검증했습니다. [실측 결과](provider-measurements.md#github-copilot-device-login)
- [ ] NVIDIA NIM, OpenRouter, OpenAI API를 자격 증명과 실제 모델로 검증합니다.
- [x] Langfuse Rust Gateway의 API 범위와 OTLP 연동 시나리오를 정리했습니다. [Gateway 시나리오](gateway-langfuse-ko.md)
- [x] 로컬 Rust Gateway에서 Chat Completions, Responses, Messages의 도구 호출·SSE·사용량을 확인했습니다. [실측 기록](provider-measurements.md#local-langfuse-ai-gateway-and-otel)
- [x] FastAPI·에이전트 실행 스팬을 OTLP/HTTP로 내보내고, `traceparent`로 같은 프로젝트에 모델 관측을 호출당 한 건 연결했습니다.
- [x] 도구 실행과 파이프라인 승인 스팬을 각 실행의 트레이스에 연결했습니다. 버전을 고정한 Compose 랩에서 재현했습니다. [재현 방법](gateway-langfuse-ko.md#격리된-compose-랩)
- [x] Helm에서 외부 Langfuse Web·Gateway와 기존 Secret을 연결했습니다. kind에서 Qwen 대화 두 턴, 검토·승인 트레이스, Web·Gateway 중단 및 복구를 확인했습니다. [실측](../README-ko.md#kind에서-외부-langfuse-연동) · [재현](gateway-langfuse-ko.md#kind에서-외부-langfuse-연동)
- [x] Aegra 실행 모드를 추가하고 Compose에서 ID 매핑, 승인·반려, SSE 재연결을 검증합니다. [재현 방법](../README-ko.md#실행-모드)
- [x] FastAPI 실행 상태와 SSE revision을 PostgreSQL에 저장합니다. Compose에서 API 재시작·복제본 전환 후 승인 대기 실행 복구와 동시 승인을 검증합니다. [재현 방법](../README-ko.md#fastapi-재시작과-복제본-전환)
- [x] FastAPI 장애 시 Aegra 전달 전, 실행 ID 저장 전, 실행 중 복구를 검증합니다. [재현 방법](../README-ko.md#승인-전달-중과-실행-중-복구)
- [x] Compose에서 승인 대기·실행 중에 Aegra와 Redis를 각각 재시작하고 SSE 재생과 중복 승인 처리를 검증합니다. [재현 방법](../README-ko.md#aegra와-redis-재시작)
- [x] Next.js와 FastAPI 배포 이미지를 각각 빌드하고 웹 Compose에서 승인과 SSE 재연결을 검증합니다. [재현 방법](../README-ko.md#배포용-웹-compose)
- [x] 새 Compose 프로젝트에서 배포 이미지와 Aegra를 연결하고 복제본 승인, SSE 재생, 의존 서비스 재시작 후 복구를 검증합니다. [재현 방법](../README-ko.md#배포용-웹과-aegra-연동)
- [x] 별도 Langfuse Compose를 빈 볼륨에서 시작하고 배포용 API 이미지로 Gateway 세 경로와 트레이스 연결을 검증합니다. [재현 방법](gateway-langfuse-ko.md#격리된-compose-랩)
- [x] FastAPI 복제본 두 대에서 부하 중 교차 취소, 사용자별 접근 제어, 담당 서버 장애 후 취소 복구를 검증했습니다. [재현 방법](#복제본-취소-검증)
- [x] [Helm 차트](../charts/agent/)를 kind에 배포했습니다. FastAPI 2개와 Aegra 2개가 PostgreSQL과 Redis를 공유합니다. 승인 대기·실행 중 담당 Pod 종료, 재개, 취소, SSE 재연결을 [6개 시나리오](../README-ko.md#kind에서-helm-검증)로 검증했습니다. 노드 및 저장소 장애 복구는 별도 범위입니다.
- [x] Helm에서 고가용 PostgreSQL·Redis의 쓰기 주소를 연결하고, kind에서 CloudNativePG·Sentinel 주 서버 전환 후 승인·재개와 SSE 재연결을 검증했습니다. [재현](kind-ha-ko.md)
- [x] OTel Collector의 PVC 전송 큐를 추가했습니다. Langfuse Web 중단이 332.29초 이어지는 동안 Collector Pod 2개를 교체한 뒤, 승인 트레이스의 관측 3건을 모두 조회했습니다. [재현](kind-ha-ko.md)
- [x] macOS와 Windows 데스크톱 번들을 빌드·설치·실행하는 공통 검사와, 두 OS에서 이를 실행하는 [워크플로우](../.github/workflows/desktop.yml)를 추가했습니다. macOS ARM64와 [Windows x64](https://github.com/jyje/agent/actions/runs/50560387804)에서 검사를 통과했습니다. [명령](../README-ko.md#데스크톱)
- [ ] 데스크톱 설치 파일에 서명과 공증을 적용합니다.
- [x] `apps/ui/tui/`에 공통 HTTP API를 사용하는 Ink TUI를 추가했습니다. Typer는 스크립트와 단건 실행을 위한 직접 SDK 진입점입니다.
- [x] OpenAI 호환과 Anthropic 호환 게이트웨이 어댑터를 추가했습니다.
- [x] 종속성 기반 DAG To-do 미들웨어(`DagTodoMiddleware`)를 도입하고, Next.js·Vue 워크벤치와 갤러리 전반에서 공통 `진행도(Progress)` 아티팩트(DAG·점선 꺾은 화살표 리스트 뷰)와 자동 재생 제어를 재사용하도록 통합했습니다.
- [x] OpenAI·Anthropic·Google AI(Gemini) 다중 API 공급자를 고유한 수정 가능 이름으로 앱 폴더에 영구 저장하고, 신뢰된 사설 LAN 기기 로그인 저장 및 세션 열기 시 자동 재연결을 지원합니다.
- [x] 영구 세션 제어(인라인 이름 변경·고정·검색·삭제), SQLite·PostgreSQL 체크포인트 기반 세션 포크(원본 세션 연결 포함), 3단 응답 메타데이터(응답시간·TTFT·TPS·토큰·추론 강도)를 추가했습니다. [설계 문서](telemetry-and-checkpoints-ko.md)
- [x] 홈, 세션, 관측성, 설정, 갤러리를 경로로 구분하고, 세션 링크를 열 때 체크포인트의 `state.messages`를 복원합니다. 기존 Orbit 사용자 데이터를 `jyje/agent`로 이전합니다.
- [x] A2UI v1.0 메시지를 검증한 뒤 보여 주는 `render_surface`, `update_surface_data` 에이전트 도구를 추가하고, Gallery에 A2UI 탭을 만들어 Next.js(`@a2ui/react`)와 Vue(`@a2ui/web_core` 위의 자체 렌더러)에서 그립니다.
- [x] 추론 델타 스트리밍, 접이식 추론·도구 카드, 공급자별 모델 목록과 첫 발화 기반 자동 제목을 지원합니다. 모델·도구 스팬에 Langfuse와 OTel GenAI 속성을 기록합니다.
- [x] 로컬 LangChain과 원격 Aegra가 [공통 실행 계약](../apps/api/fastapi/execution_runtime.py)을 공유하며, 설정에서의 라이브 런타임 전환·클라우드 가드·`~/.jyje/agent/bin/` 허용 목록 로컬 런처를 지원합니다. [독립 Aegra 서버](../compose.aegra-server.yml)와 FastAPI의 `/providers/catalog`는 설정 해시를 기준으로 고정·탐색 모델을 병합하고 원격 탐색을 한 단계로 제한합니다.
- [x] 선택적 FastAPI OIDC 로그인 플러그인, Next.js·Vue 로그인 화면, Helm 차트 설정과 authentik 구성 가이드를 추가했습니다. [OIDC 가이드](oidc-ko.md)
- [x] 모델 우선 탐색과 사용자별 공급자 설정, 설정 화면의 서버 모델 선택·탐색 편집과 Helm 공급자 설정을 추가했습니다. [공급자 안내](providers-ko.md)
- [x] 공식 shadcn 컴포넌트로 응답을 렌더링하고 이미지·YouTube 임베드를 지원하며, 모든 갤러리 탭의 단일 대화 리플레이와 분리된 테스트 워크스페이스 기반의 Tests 탭을 추가했습니다.
- [x] 단일 Argo CD Application GitOps에 맞춰 [Helm 차트](../charts/agent/)를 표준화했습니다(`externalPostgres`, RFC 3986 퍼센트 인코딩 시크릿 URL과 클러스터 모드 가드를 지원하는 `externalRedis`, 최상위 `ingress`, `extraResources`, 공통 라벨, 스케줄링·메타데이터 제어). [운영 배포 가이드](production-ko.md)
- [x] 로컬·단독·Sentinel 런타임에 영향을 주지 않도록 분리된 Aegra용 선택적 Redis Cluster 어댑터(`apps/api/aegra/redis_cluster.py`, `REDIS_CLUSTER_MODE=true`로 활성화)를 추가했습니다.
- [x] 저장소·시크릿·외부 연결이 없는 인메모리 오프라인 서버로 게스트 트래픽을 격리 프록시하고, 브라우저 저장소에 게스트 상태를 남기지 않으며, 다른 로그인 수단이 있는 공개 주소에서 액세스 토큰 폼을 숨기는 게스트 보기(`guest.enabled`)를 추가했습니다. [OIDC·게스트 가이드](oidc-ko.md)

## 복제본 취소 검증

[테스트 전용 Compose 설정](../compose.replica-test.yml)은 임시 루프백 포트와 실험용 계정 두 개를 사용합니다. [검증 스크립트](../scripts/check_replica_cancellation.py)는 체크포인트 쓰기를 잠시 막고 API 한 대를 강제 종료한 후 재시작합니다. 별도의 빈 프로젝트에서만 실행하세요.

```sh
docker compose -p agent-cancel-check -f compose.aegra.yml -f compose.replica-test.yml --profile replicas up --build -d --wait
uv run python -m scripts.check_replica_cancellation
docker compose -p agent-cancel-check -f compose.aegra.yml -f compose.replica-test.yml --profile replicas down -v
```

- `remote` 모드에서 PostgreSQL과 `AGENT_AEGRA_RECOVERY=1`을 함께 사용합니다. 어느 복제본이든 소유자를 확인한 뒤 현재 실행 단계의 취소 요청을 저장합니다. 담당 서버만 Aegra를 중단하고 최종 SSE 이벤트를 기록합니다. 10초 안에 확인되지 않으면 API는 `503`과 `Retry-After`를 반환하며 취소 요청은 유지됩니다.
- 실행 중 8건과 대기열 4건에 반대편 복제본으로 취소를 두 번씩 요청합니다. Aegra 실행 8건의 중단, 대기열 4건의 미실행, 두 API의 연속된 SSE 기록과 단일 종료 이벤트를 확인합니다.
- 인증 누락·오류는 `401`, 다른 사용자의 실행·세션 접근은 `404`입니다. 복제본 간 로그인 쿠키 폐기, 승인 대기 취소, 승인 후 담당 API가 종료되어도 중복 실행 없이 취소되는지 확인합니다.

## 기본 명령

```sh
uv sync
uv run agent-workbench chat --provider fake --stream "Count words in one two three"
uv run agent-workbench pipeline --decision approve "one   two"
uv run python -m pytest
pnpm --filter @workbench/api-client test
pnpm --filter @workbench/tui start
uv run --group notebooks jupyter lab
```

파이프라인의 `--decision`을 생략하면 터미널에서 초안을 본 뒤 승인할 수 있습니다. Ink TUI는 실행 중인 FastAPI에 연결합니다. Typer CLI와 테스트는 별도 서버 프로세스 없이 실행할 수 있습니다. [Typer 명령](https://typer.tiangolo.com/tutorial/commands/) · [Typer 테스트](https://typer.tiangolo.com/tutorial/testing/)
