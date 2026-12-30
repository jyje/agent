<div align="center">

# jyje/agent

<img src="packages/design-tokens/jyje.png" width="112" height="112" alt="jyje 로고" />

Kubernetes 배포, 로컬 개발, 설치형 데스크톱 앱을 위한 풀스택 LLM 에이전트 템플릿입니다.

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

**배포·연동 예정**

[![Aegra](https://img.shields.io/badge/Aegra-43536B?style=flat-square)](https://www.aegra.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Helm](https://img.shields.io/badge/Helm-0F1689?style=flat-square&logo=helm&logoColor=white)](https://helm.sh/)
[![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?style=flat-square&logo=kubernetes&logoColor=white)](https://kubernetes.io/)

[English](README.md) / [한국어](README-ko.md) / [아키텍처](docs/architecture-ko.md) / [로드맵](docs/roadmap-ko.md)

</div>

## 개요

대화형 Deep Agents와 사용자 승인형 LangGraph 파이프라인을 한 템플릿에 담습니다. 배포 목표는 Helm을 통한 고가용성 Kubernetes 운영, 로컬 개발, 설치형 데스크톱 앱입니다. 로컬 실행과 macOS ARM64, Windows x64 데스크톱 패키징을 검증했습니다. Helm 차트로 kind에서 API와 워커 Pod 장애 복구를 검증했습니다.

**Chat**에서 질문을 보내고 도구 사용 내역을 확인하며 대화를 이어갈 수 있습니다. **Workflow**에서 텍스트를 보내면 초안을 검토한 뒤 승인, 거절 또는 취소할 수 있습니다. Next.js, Vue, macOS·Windows용 Tauri 앱은 같은 FastAPI 계약을 사용합니다. Tauri에는 Vue 화면을 번들링합니다.

## 에이전트 랜드스케이프

실선은 구현된 연결을, 점선은 연동·배포 예정 경로를 나타냅니다.

```mermaid
flowchart TB
    UI["웹: Next.js · Vue | 터미널 UI: Ink"] --> API["FastAPI · OpenAPI · SSE"]
    Desktop["데스크톱: Tauri · Vue"] --> Sidecar["로컬 FastAPI 사이드카"]
    CLI["Typer CLI · 스크립트 · Jupyter"] --> Core["core/ · Python SDK"]
    API -->|"직접 실행"| Core
    API -->|"LangGraph SDK"| AgentAPI["Aegra"]
    AgentAPI --> Core
    AgentAPI -->|"그래프 체크포인트"| Postgres["PostgreSQL"]
    AgentAPI --> Redis["Redis 스트림 브로커"]
    API -->|"실행 상태와 SSE revision"| Postgres
    Sidecar --> Core
    Core --> Runtime["Deep Agents 대화 · LangGraph 승인형 파이프라인"]
    Runtime --> Models["FakeLLM · 직접 공급자 · 호환 API"]
    Models --> LiteLLM["LiteLLM Proxy"]
    Models --> Gateway["Langfuse AI Gateway · Rust"]
    Gateway --> Upstream["연결된 모델 공급자"]
    Gateway --> Traces["Langfuse Web · 모델 관측과 앱 트레이스"]
    API -->|"OpenTelemetry · OTLP/HTTP"| Traces
    AgentAPI -->|"OpenTelemetry · OTLP/HTTP"| Traces
    Cluster["Helm · kind"] --> API
```

| 영역 | 기능 | 툴체인과 지원 상태 |
| --- | --- | --- |
| 에이전트 SDK | 대화·도구 호출, 파이프라인 승인·재개 | [`core/`](core/) · Python, uv, LangChain, Deep Agents, LangGraph · 구현 |
| 제품 API | 실행 생성·조회·취소, 승인, SSE 재연결 | [FastAPI](apps/api/fastapi/) · OpenAPI, Uvicorn, [공통 TypeScript 클라이언트](packages/api-client/) · 구현 |
| 실행 모드 | FastAPI 직접 실행, Aegra 대화·파이프라인 실행 | [FastAPI, LangGraph SDK, Aegra, PostgreSQL, Redis](#실행-모드) · Compose에서 승인·반려 및 SSE 재연결 검증 |
| 실행 복구 | FastAPI 장애 뒤 승인 대기·전달 중·실행 중 작업 복구와 SSE 재생 | [FastAPI 복제본과 PostgreSQL](#fastapi-재시작과-복제본-전환) · Compose 검증 |
| 웹 컨테이너 | Next.js와 FastAPI를 각각 배포용 이미지로 실행 | [배포용 웹 Compose](#배포용-웹-compose) · 동일 출처 API와 SSE |
| 의존 서비스 복구 | Aegra와 Redis를 각각 재시작한 뒤 파이프라인 복구 | [Aegra·Redis 재시작 테스트](#aegra와-redis-재시작) · Compose 검증 |
| 화면 | Deep Agents 대화와 Pipeline 작업 화면, 터미널 대화·승인, 설치형 앱 | [Next.js](apps/ui/next/)는 shadcn/ui AI Elements, [Vue](apps/ui/vue/)와 [Tauri](apps/ui/tauri/)는 shadcn-vue AI Elements, 터미널은 [Ink](apps/ui/tui/)를 사용합니다. |
| 직접 실행·검증 | SDK 단건 실행, 실습, 회귀 테스트 | [Typer](apps/cli/), [예제](examples/), [Jupyter](notebooks/), [pytest](tests/), FakeLLM · 구현 |
| 추론 공급자 | 직접 공급자와 OpenAI·Anthropic 호환 API | [Codex·NIM·OpenRouter·OpenAI](docs/providers-ko.md) · 어댑터 구현, Codex 실호출 및 LiteLLM 로컬 프록시 [검증](docs/provider-measurements.md) |
| 추론 Gateway | 네이티브 추론 라우팅과 모델 호출 관측 | [Langfuse Rust Gateway](docs/gateway-langfuse-ko.md) · 기존 호환 어댑터 재사용, 로컬 Rust Gateway 세 경로 실측 |
| 관측 | FastAPI·에이전트 실행과 모델 관측을 같은 트레이스로 연결 | [OpenTelemetry → Langfuse Web](docs/gateway-langfuse-ko.md) · 실행·도구·승인 스팬 로컬 검증 · [kind 실추론·장애 복구](#kind에서-외부-langfuse-연동) |
| Kubernetes | API·워커 Pod 장애 후 재개, 취소, SSE 재연결 | [Helm 차트](charts/agent/) · [kind 실측](#kind에서-helm-검증) |

[대화와 도구 실행 시퀀스](docs/gateway-langfuse-ko.md#대화와-도구-실행) · [파이프라인 승인 시퀀스](docs/gateway-langfuse-ko.md#파이프라인-승인)

## 빠른 시작

Python 3.11 이상, uv, 최신 Corepack이 지원하는 Node.js를 준비합니다. Corepack 0.37은 Node.js 22.22.2 이상(22.x), 24.15.0 이상(24.x) 또는 26 이상을 지원합니다. Corepack은 처음 한 번 설치하며, 프로젝트에서는 저장소에 고정된 pnpm 버전을 사용합니다. [Corepack 설치 가이드](https://github.com/nodejs/corepack#how-to-install)

```sh
npm install --global corepack@latest
corepack enable pnpm
corepack install --global pnpm@latest
pnpm install --frozen-lockfile
uv sync
pnpm dev
```

`pnpm dev`는 Next.js와 FastAPI를 함께 실행합니다. Next.js는 Fast Refresh를 사용하고, FastAPI는 `apps/api/fastapi/` 또는 `core/src/` 아래 Python 파일이 바뀌면 리로드됩니다. Next.js의 `/api` 요청은 FastAPI로 전달됩니다. 한쪽만 실행하려면 `pnpm dev:api` 또는 `pnpm dev:web`을 사용합니다. Vue는 별도 터미널에서 `pnpm --filter @workbench/vue dev`로 실행합니다.

| 화면 | 주소 |
| --- | --- |
| Next.js | [127.0.0.1:3000](http://127.0.0.1:3000) |
| Vue | [localhost:1420](http://localhost:1420) |
| FastAPI OpenAPI 문서 | [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |

**Workflow**에서는 초안 생성, 사람의 검토, 결과 반환 단계를 확인할 수 있습니다. **Try text cleanup**으로 예제를 채우고 제출한 뒤 **Approve** 또는 **Reject**를 선택합니다. **Deep Agents**에서는 **Count words**로 스트리밍 응답과 도구 호출을 확인할 수 있습니다. 개발용 API의 기본 모델은 FakeLLM입니다. 다른 공급자를 사용하려면 실행 전에 `LLM_PROVIDER`를 설정합니다. 직접 실행 모드는 대화, 승인 대기 상태, 관측 기록을 SQLite(`~/.jyje/agent/state.sqlite3` 또는 `AGENT_STATE_PATH`)에 저장해 FastAPI 재시작 후에도 복구합니다. [LLM 공급자 가이드](docs/providers-ko.md)

### 개인 모델 설정

**Deep Agents**에서 **AI review**를 선택하고 메시지를 보낸 뒤 계획을 승인하세요. 단어 수 계산과 모델의 문장 검토가 병렬로 진행됩니다. DAG의 **AI review** 노드를 클릭하면 검토 결과를 볼 수 있습니다. **Plan a workflow**는 대문자 변환을 병렬로 실행합니다. **Make a to-do list**와 **Count words**에서는 개별 도구를 사용합니다. **Workflow** 탭에서는 모델이 초안 승인 전후의 진행 상황을 설명합니다.

[Next.js](http://localhost:3000) 또는 [Vue](http://localhost:1420)의 사이드바 **설정**에서 영어와 한국어를 선택하고 공급자 여러 개를 활성화할 수 있습니다. 프롬프트 입력창에서 연결된 모델을 검색하세요. 모델을 바꾸면 새 스레드가 시작됩니다. 예제는 입력창에 먼저 채워지므로 전송 전에 실행 방식을 확인할 수 있습니다.

| 모드 | 설정과 동작 |
| --- | --- |
| FakeLLM | 오프라인 패턴 매칭으로 응답합니다. 추론당 약 600ms 대기 후 초당 약 200 추정 토큰으로 스트리밍합니다. 검토 작업은 2.5초 대기합니다. |
| LLM 없음 | 워크플로우 전용입니다. 모델 요약 없이 초안 작성, 검사, 승인을 실행합니다. |
| OpenAI / NVIDIA NIM | 임시 키를 각각 입력합니다. 각 공급자의 `/v1/models`에서 알려진 비대화형 모델을 제외합니다. 모델마다 도구 지원, 잔여 한도와 실제 추론 권한이 다를 수 있습니다. |
| Codex | API 호스트에 Codex CLI를 설치하고 [OpenAI 기기 로그인](https://developers.openai.com/codex/auth/)을 승인합니다. 별도 임시 홈에서 앱 서버를 실행하고 모델 목록을 가져옵니다. |
| GitHub Copilot | 로컬에서는 API 호스트에서 `uv run python -m copilot download-runtime`을 실행해 SDK에 맞는 런타임을 받습니다. 체크섬도 함께 확인합니다. 로그인에 쓰는 GitHub Copilot CLI도 설치합니다. 그다음 별도 임시 홈에서 기기 로그인을 시작합니다. 공유 키체인을 사용하지 않으며, 로컬 API의 전용 경로에 CLI 인증 상태를 보존합니다. 자체 앱을 사용하려면 [기기 로그인을 활성화한 OAuth 앱](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps)의 ID를 API 환경 변수 `GITHUB_COPILOT_CLIENT_ID`에 지정합니다. Copilot 권한이 있는 계정으로 로그인하면 SDK에서 정책상 허용된 모델을 가져옵니다. |
| 서버 기본값 | 호스트 설정을 사용합니다. Aegra는 원격 서버에서 모델을 관리합니다. 갤러리는 별도 서버 설정을 사용합니다. |

신뢰할 수 있는 API와 localhost 또는 HTTPS에서 계정을 연결하세요. `AGENT_USER_TOKENS`(`alice=token1,bob=token2` 또는 JSON)나 `AGENT_API_TOKEN`을 설정하면 웹·TUI·API 전반에서 사용자별 인증을 강제합니다. 웹 사용자는 [OIDC 공급자](docs/oidc-ko.md)로 로그인하게 할 수도 있습니다. 로그에서 `X-Agent-Key`를 제외하세요. 로그인을 요구하지 않을 때도 브라우저마다 격리된 `HttpOnly` 세션 쿠키를 발급해 다른 브라우저나 기기에서 실행·승인·관측 기록에 접근할 수 없습니다. 체크를 해제하거나 새로고침하면 브라우저의 공급자 인증 정보가 지워집니다. API의 기기 연결은 승인 후 최대 한 시간 유지됩니다. 이 기능은 직접 모드의 단일 API 워커에서 사용하세요. CLI 어댑터는 구조화된 응답을 반환하고 도구 실행은 Agent에 요청합니다. 실제 모델은 계획 생성과 승인 후 실행 모두 비용이 발생할 수 있습니다.

**WireGuard로 휴대폰에서 디버깅**할 때는 브라우저로 사설 IPv4 주소를 열고 **설정 → 이 사설 주소에서 모델 사용 허용**을 켭니다. 표시된 주소와 포트가 맞는지 확인하고 Codex에서 기기 로그인을 진행하세요. 이 옵션은 현재 탭과 주소에만 적용됩니다. 휴대폰은 Mac에 저장한 로그인을 읽지 않으며 새로고침 후 다시 로그인해야 합니다. HTTP는 자체 암호화가 없고 앱은 VPN 연결 여부를 감지하지 않습니다. 기기에서 서버까지 신뢰할 수 있는 경로에서만 사용하세요. 옵션을 끄면 임시 연결을 해제합니다.

기기 코드 또는 복사 아이콘을 누르면 코드가 복사됩니다. 로컬 개발 환경에서 localhost 또는 127.0.0.1의 1420/3000 포트와 루프백 API 8000 포트를 사용할 때 API 호스트의 `~/.jyje/agent/auth/{codex,copilot}`에 기기 로그인을 보존합니다. 평문 인증 정보와 Copilot CLI 상태가 포함될 수 있으므로 버전 관리와 백업에서 제외하세요. 체크 해제 시 브라우저 연결을 끊고 파일은 유지합니다. 다시 체크하면 기존 인증을 불러옵니다. 인증을 완전히 제거하려면 연결 해제 후 해당 공급자 디렉터리를 지우고 공급자에서 접근 권한을 철회하세요. 원격 배포에서는 임시 인증을 사용합니다.

로컬 직접 모드에서 입력창의 Codex 모델을 선택하면 현재 탭의 `sessionStorage`에 모델 ID만 기록합니다. 새로고침할 때 저장된 기기 인증으로 모델 목록을 다시 조회합니다. 같은 모델의 사용 권한이 확인되어야 전송과 승인이 가능합니다. 모델을 바꾸거나 Codex를 해제하면 이 탭의 선택 기록을 지웁니다. 새로고침으로 추론을 시작하거나 기존 요청을 다시 제출하지 않습니다.

**관측성**에서 세션의 트레이스를 선택하면 실행 결과, 합산 토큰 사용량과 하위 스팬을 확인할 수 있습니다. 추론을 펼치면 모델, 공급자, 소요 시간, 도구 요청과 공급자가 보고한 토큰 수가 표시됩니다. 화면의 입력과 출력은 실행 기록에서 가져오고 로컬 스팬에는 원문을 저장하지 않습니다. 실행 중인 트레이스를 열어 두면 약 1초마다 종료된 스팬을 불러옵니다. 상위 스팬이 종료되면 하위 스팬이 그 아래에 표시됩니다. 승인 대기와 실행 종료 시 마지막으로 갱신하고, 패널을 닫으면 자동 조회를 멈춥니다.

**새 세션**은 첫 전송 시 기록에 추가됩니다. 직접 모드는 사용자별 최근 스레드 최대 100개와 LangGraph 체크포인트, 승인 대기 상태, 스팬, 토큰 합계, 평가를 SQLite에 영속화하며, 새로고침 시 추가 추론 없이 열려 있던 세션을 복원합니다. **관측성** 상단에서는 누적 평가 비율과 모델 호출·입출력 토큰 합계를 요약하고, 현재 사용자 소유의 실행을 ID로 조회할 수 있습니다. 좋아요와 싫어요로 실행별 평가 하나를 수정합니다.

Langfuse를 사용하려면 `observability` 그룹을 설치한 뒤 `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`와 `OTEL_EXPORTER_OTLP_TRACES_HEADERS`를 지정하세요. 점수 동기화에는 API의 `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`가 필요합니다. 아래 로컬 검증은 Docker 실습 환경에서 한 세션의 두 트레이스와 점수 수정을 확인합니다. Langfuse v4 events_only에서는 공개 점수 조회 API가 비활성화되므로 ClickHouse에서 최종 값을 확인합니다.

```sh
uv run --locked python -m pytest -q tests/api/test_personal.py tests/api/test_session_model.py
uv run --locked python -m scripts.langfuse_lab start --project agent-langfuse-verify --port-base 18340
uv run --locked --group observability python -m scripts.check_personal_observability --project agent-langfuse-verify --port-base 18340
uv run --locked python -m scripts.langfuse_lab stop --project agent-langfuse-verify --port-base 18340
```

Next.js와 Vue의 **Gallery**에서 실제 대화, 워크플로우, A2UI 실행을 재생하고 화면 렌더링 테스트를 실행합니다. 모든 탭이 같은 탐색 및 녹화 컨트롤을 사용하며 미리보기 아래에서 시나리오 ID, **Agent state**, **Source paths**를 확인할 수 있습니다.

**Workflow DAG** 섹션은 Next.js의 React Flow와 Vue·Tauri의 Vue Flow에서 시나리오 ID와 소스 경로를 공유합니다. [병렬 실행 시나리오](http://127.0.0.1:3000/gallery?scenario=pipeline.dag.parallel#workflow-dag)나 [Vue 갤러리](http://localhost:1420/gallery?scenario=pipeline.dag.parallel)를 열어볼 수 있습니다. Tauri에서는 **Gallery**를 열고 **Workflow** 탭을 선택합니다.

대화는 `/gallery?tab=chat#2`, 워크플로우는 `/gallery?tab=workflow#2`, A2UI는 `/gallery?tab=a2ui#2`, 테스트는 `/gallery?tab=tests#2`로 엽니다. 기존 `/gallery#2` 링크는 워크플로우로 연결됩니다. 한 탭의 시나리오는 하나의 대화로 이어집니다. 번호 링크로 열면 이전 메시지를 위에 둔 채 해당 시나리오의 질문 위치로 이동하고, 뒤쪽 시나리오를 재생하면 앞선 시나리오를 먼저 실행합니다. **Auto-play**를 켜면 선택한 시나리오부터 끝까지 재생합니다. 끄면 선택한 위치로 이동만 하고 **Play**가 그 시나리오만 재생합니다. 모든 탭이 실제 실행 이벤트를 브라우저에 저장하며 리플레이에 재사용합니다. **Download OTLP JSON**은 워크플로우 이벤트를 스팬 이벤트로 내보냅니다. 공통 조작과 재생 규칙은 [Gallery Design 스킬](.claude/skills/gallery-design/SKILL.md)에 있습니다.

A2UI 탭은 에이전트가 `render_surface`와 `update_surface_data` 도구로 그린 화면을 보여 줍니다. Next.js는 `@a2ui/react`로, Vue는 `@a2ui/web_core` 위에 직접 만든 렌더러로 그립니다. 폼에 입력하고 버튼을 누르면 렌더러가 에이전트에 돌려보내는 액션을 확인할 수 있고, 잘못된 화면이 거부되는 과정도 볼 수 있습니다.

Tests 탭은 화면에서 깨진 적이 있는 응답(표, 목록과 코드, 이미지와 YouTube, 안전하지 않은 HTML, 실행 정보 팝업)을 재생하고 브라우저에 제대로 그려졌는지 검사합니다. 화면을 바꾼 뒤 **Play**를 누르면 항목마다 통과 여부가 표시되며, 전체 보고서는 **Agent state**에 있습니다. 항상 오프라인 모델과 별도 작업 공간을 사용하므로 내 세션, 관측성 화면, 외부로 내보내는 트레이스에는 남지 않습니다. 탭 안에 전용 관측성 화면이 있고, **New session**을 누르면 이전 테스트 실행을 지웁니다. 새 기능을 추가할 때는 `packages/api-client/gallery-tests.ts`에 시나리오와 검사를, `core/src/agent_workbench_core/fake_llm.py`의 `RENDER_REPLIES`에 고정 응답을 추가합니다.

Workflow 탭의 **Execute a workflow plan**을 선택하면 FastAPI 직접 모드 또는 Aegra로 의존성 그래프를 실행합니다. DAG에서 실시간 작업 상태, 로그, JSON 결과를 확인할 수 있습니다. 다른 에이전트에서 자체 작업 핸들러를 등록하는 방법은 [에이전트 WorkflowPlan 계약](docs/agent-workflow-plan.md)에 있습니다.

## 배포용 웹 Compose

저장소 루트에서 Next.js standalone 이미지와 FastAPI 이미지를 빌드하고 Docker Compose로 실행합니다.

```sh
docker compose -p agent-web -f compose.web.yml up --build -d --wait
uv run python -m scripts.check_web_compose --check-restarts
```

[127.0.0.1:18310](http://127.0.0.1:18310)을 엽니다. Next.js만 호스트 포트를 열고, 실행 시 설정한 `AGENT_API_URL`을 사용해 Compose 네트워크의 FastAPI로 `/api` 요청을 전달합니다. 포트는 `WORKBENCH_WEB_PORT`로 바꿀 수 있습니다. 스모크 스크립트는 `--project`에 해당하는 포트를 조회하며, 서비스를 재시작하지 않는 검사에서는 `--url`로 주소를 지정할 수 있습니다. 두 이미지는 pnpm·uv 잠금 파일을 사용하고 비루트 사용자로 실행합니다. [Next.js standalone 출력](https://nextjs.org/docs/app/api-reference/config/next-config-js/output)

이 구성은 직접 실행 모드와 FakeLLM을 사용하며 SQLite 상태를 명명된 볼륨(`orbit_state`)에 보존합니다. 스모크 스크립트는 배포용 정적 파일, 승인, SSE 재연결, 도구 호출과 스트리밍을 확인합니다. `--check-restarts`는 Next.js 재시작 중 FastAPI가 승인 대기 실행을 유지하는지 검사합니다. FastAPI 중단 중에는 웹 페이지가 열리고 `/api/health`는 `502`를 반환하며, API가 돌아오면 새 실행을 시작할 수 있는지도 검사합니다.

## 실행 모드

| FastAPI 설정 | 실행 방식 |
| --- | --- |
| `AGENT_EXECUTION_MODE=direct` (기본값) | FastAPI가 SDK 그래프를 같은 프로세스에서 실행합니다. 빠른 시작에서 이 모드를 사용합니다. |
| `AGENT_EXECUTION_MODE=aegra` | FastAPI가 LangGraph SDK로 Aegra에 등록된 그래프를 실행합니다. `AEGRA_URL`에 서버 주소를 지정하고, 인증이 필요하면 `AEGRA_API_KEY`를 설정합니다. API 인스턴스 간 실행 상태를 공유하려면 `AGENT_RUN_DATABASE_URL`을 지정합니다. |

Docker Compose 2.24.4 이상에서 `uv sync` 후 저장소 루트의 Aegra 실습 환경을 실행합니다. 동일한 FastAPI 배포 이미지가 Aegra 0.13.3, PostgreSQL, Redis와 연결되며 대화에는 FakeLLM을 사용합니다. 포트는 루프백에만 열고 Aegra 인증 모드는 `noop`을 사용합니다.

```sh
docker compose -p agent-aegra -f compose.aegra.yml up --build -d --wait
uv run python -m scripts.check_aegra
```

스크립트는 승인 대기 상태의 SSE를 끊고 `Last-Event-ID`로 재연결한 뒤, 새 연결이 열린 상태에서 결정을 제출합니다. 승인·반려·취소 결과, 유지되는 제품 실행 ID, 최초 실행과 재개에 각각 부여되는 Aegra 실행 ID, 중복 결정 거절, FakeLLM 도구 실행과 스트리밍 출력을 확인합니다.

FastAPI는 [18400번 포트](http://127.0.0.1:18400/docs), Aegra는 [18426번 포트](http://127.0.0.1:18426/docs)에서 접근합니다. Next.js를 Compose API에 연결하려면 `AGENT_API_URL=http://127.0.0.1:18400 pnpm dev:web`을 실행합니다. Vue와 Ink도 `AGENT_API_URL`을 사용할 수 있습니다. 호스트의 개발용 FastAPI를 Compose Aegra에 연결하려면 `AGENT_EXECUTION_MODE=aegra AEGRA_URL=http://127.0.0.1:18426 pnpm dev:api`를 실행합니다.

Compose에서 직접 실행으로 전환하려면 `up` 명령 앞에 `AGENT_EXECUTION_MODE=direct`를 붙입니다. 모드를 바꾸면 API 컨테이너가 다시 생성되며, 메모리에 있던 실행 기록은 초기화됩니다.

### 배포용 웹과 Aegra 연동

```sh
docker compose -p agent-aegra -f compose.aegra.yml --profile web --profile replicas up --build -d --wait
uv run python -m scripts.check_web_compose --with-aegra --check-restarts
```

[127.0.0.1:18410](http://127.0.0.1:18410)을 엽니다. 테스트는 첫 API가 중지된 동안 복제본에서 승인하고, 첫 API가 돌아오면 Next.js가 저장된 SSE 이벤트를 재생하는지와 Aegra 재개가 한 번인지 확인합니다. 이 구성에서 Next.js는 첫 API로 요청을 전달합니다. 여러 실습 환경을 병행하려면 시작할 때 `WORKBENCH_API_PORT`, `WORKBENCH_API_REPLICA_PORT`, `WORKBENCH_AEGRA_PORT`, `WORKBENCH_AEGRA_WEB_PORT`를 지정하고 스크립트에 같은 `--project`를 전달합니다. 재시작 검사는 해당 프로젝트가 게시한 포트를 조회합니다.

### FastAPI 재시작과 복제본 전환

`AGENT_RUN_DATABASE_URL`을 설정하면 FastAPI는 실행 상태와 SSE revision을 PostgreSQL에 저장합니다. 같은 데이터베이스에 Aegra는 그래프 체크포인트를 별도로 저장합니다. Compose 실습 환경에는 두 저장소가 설정되어 있습니다. 직접 실행 모드와 실행 DB 주소를 설정하지 않은 Aegra 모드의 제품 실행 상태는 메모리에 저장합니다.

```sh
docker compose -p agent-aegra -f compose.aegra.yml --profile replicas up -d --wait
uv run python -m scripts.check_aegra_failover
```

스크립트는 파이프라인이 승인 대기에 도달하면 첫 FastAPI 컨테이너를 재시작합니다. 별도 시나리오에서는 [18400번 포트](http://127.0.0.1:18400/docs)에서 실행을 승인 대기 상태로 만든 뒤 첫 API를 중지하고, [18401번 포트](http://127.0.0.1:18401/docs)에서 승인합니다. 첫 API가 돌아오면 양쪽 모두 `Last-Event-ID` 이후 revision을 재생하는지 확인합니다. 동시 승인에는 HTTP `202`와 `409`가 반환되고 Aegra 재개는 한 번만 실행됩니다.

#### 승인 전달 중과 실행 중 복구

```sh
uv run python -m scripts.check_aegra_recovery
```

승인 결정이 저장됐지만 Aegra가 받기 전, Aegra가 받았지만 FastAPI에 실행 ID가 저장되기 전, 그리고 연결된 Aegra 실행이 진행 중일 때 첫 FastAPI를 중지합니다. 나머지 복제본이 각 파이프라인을 완료하고, Aegra 재개가 한 번만 실행됐는지와 최종 SSE 결과를 확인합니다.

Compose는 `AGENT_AEGRA_RECOVERY=1`을 사용합니다. 이 모드는 공유 PostgreSQL과 Aegra 0.13.3 실행 스키마를 사용하며, 세션 단위 advisory lock을 지원하는 직접 연결이나 세션 풀 연결이 필요합니다. 검증 중에는 Aegra·PostgreSQL·Redis가 계속 실행됩니다. [실행 수명과 상태 저장](docs/architecture-ko.md#aegra-실행)

### Aegra와 Redis 재시작

Aegra Compose 실습 환경을 띄운 뒤 아래 스크립트를 실행합니다. FastAPI와 PostgreSQL을 계속 실행하면서 Aegra와 Redis를 하나씩 중단하고 재시작합니다.

```sh
uv run python -m scripts.check_aegra_dependencies
```

서비스 하나만 검사하려면 `--service aegra` 또는 `--service redis`를, 승인 대기나 실행 중 상태만 검사하려면 `--phase waiting` 또는 `--phase running`을 지정합니다. 실행 중 테스트에서는 대상 컨테이너가 중단될 때까지 PostgreSQL 체크포인트 쓰기를 잠가 재개된 그래프가 실행 중인 시점에 장애를 재현합니다.

`--service postgres`는 PostgreSQL 재시작 후 저장된 승인 체크포인트를 검증합니다. `--phase dispatch`는 Aegra 또는 Redis가 중지된 동안 승인 요청을 제출합니다. 실습 환경의 기본 Aegra 설정에서는 Redis 큐 복구에 2분 이상 걸릴 수 있습니다.

| 재시작한 서비스 | 승인 대기 | 승인 후 실행 중 |
| --- | --- | --- |
| Aegra | 같은 PostgreSQL 체크포인트에서 승인 후 완료 | 같은 Aegra 실행 ID로 복구, lease 만료 후 worker 재시도 1회, 재시작 명령부터 검증까지 32.1초 |
| Redis | 같은 PostgreSQL 체크포인트에서 승인 후 완료 | 같은 Aegra 실행 ID로 완료, worker 재시도 0회, 재시작 명령부터 검증까지 3.0초 |

네 경우 모두 `Last-Event-ID: 2` 이후 FastAPI SSE revision `3`, `4`를 재생했고, 중복 승인 요청은 HTTP `409`로 거절됐습니다. Aegra 스레드에는 최초 승인 대기 실행과 재개 실행 1건만 있었습니다. Aegra 중단 후 worker 재시도에서도 같은 재개 실행 ID를 사용했습니다. 재연결 검증 대상은 PostgreSQL을 사용하는 제품 SSE입니다.

## 운영 배포

[Next.js, FastAPI, Aegra 릴리스와 클러스터 배포 가이드](docs/production-ko.md)

## kind에서 Helm 검증

[Helm 차트](charts/agent/)는 FastAPI 2개와 Aegra 2개를 배포합니다. PostgreSQL은 실행 상태, SSE 이벤트, 체크포인트를 공유하고 Redis는 워커 큐를 담당합니다. PostgreSQL과 Redis는 각각 PVC 하나를 사용합니다. [kind 설정](charts/agent/values-kind.yaml)은 로컬 이미지 전용(`imagePullPolicy: Never`)이며 워커 임대 시간은 9초입니다.

현재 코드로 빌드한 이미지가 있으면 다음 빌드는 건너뜁니다. 처음 빌드할 때는 기반 이미지와 패키지 다운로드가 필요할 수 있습니다.

```sh
docker build -t jyje-agent-api:kind -f apps/api/fastapi/Dockerfile .
docker build -t agent-replica-test-aegra:local -f apps/api/aegra/Dockerfile .
```

이번 실측에서는 기존 Compose 테스트 이미지의 의존성을 재사용했습니다. 같은 버전의 코어와 의존성이 들어 있는 `agent-replica-test-api:local`이 있다면 API 소스만 다음과 같이 교체할 수 있습니다.

```sh
printf '%s\n' 'FROM agent-replica-test-api:local' 'COPY *.py /app/apps/api/fastapi/' | docker build --network=none --pull=false -t jyje-agent-api:kind -f - apps/api/fastapi
```

Docker에 아래 노드·데이터베이스 이미지도 준비합니다. [검증 스크립트](scripts/check_kind_recovery.py)는 체크포인트 쓰기를 일시 정지하고 담당 Pod를 삭제합니다. 전용 클러스터와 아래 이름을 그대로 사용하세요.

```sh
export KUBECONFIG="$(mktemp -d)/kind.yaml"
kind create cluster --name jyje-agent-lab --image kindest/node:v1.37.0 --kubeconfig "$KUBECONFIG" --wait 100s
kind load docker-image --name jyje-agent-lab jyje-agent-api:kind agent-replica-test-aegra:local pgvector/pgvector:pg18 redis:7-alpine
helm lint charts/agent -f charts/agent/values-kind.yaml
helm upgrade --install agent charts/agent -f charts/agent/values-kind.yaml -n agent-lab --create-namespace --wait --timeout 4m
uv run python -m scripts.check_kind_recovery
```

**단일 노드 실측** · kind v0.33.0, Kubernetes v1.37.0, Helm v4.3.3, Aegra 0.13.3. 모델 키가 필요 없는 워크플로우를 사용했습니다. 아래 시간은 Pod 삭제 명령이 끝난 뒤 재연결한 API에서 최종 상태를 확인하기까지의 단일 측정값입니다. 승인 대기 사례는 교체 후 승인 동작을 확인합니다.

| 검증 옵션 | 중단한 Pod와 시점 | 최종 상태 | SSE 리비전 | 종료 확인 후 경과 |
| --- | --- | --- | --- | --- |
| `waiting` | 승인 대기 중 FastAPI | 승인 후 완료 | 6 → 9 | 해당 없음 |
| `waiting-worker` | 승인 대기 중 Aegra | 승인 후 완료 | 6 → 9 | 해당 없음 |
| `api` | 승인 후 FastAPI | 다른 복제본이 인계해 완료 | 6 → 9 | 0.29초 |
| `worker` | 승인 후 Aegra | 워커 재시도 1회 후 완료 | 6 → 10 | 9.79초 |
| `api-cancel` | FastAPI 종료 후 취소 | 원격 중단 확인 | 6 → 9 | 0.74초 |
| `worker-cancel` | Aegra 종료 후 취소 | 원격 중단 확인 | 6 → 9 | 9.47초 |

모든 경우에 대기 시점의 `Last-Event-ID`부터 누락 없이 이어졌고 추가 승인은 HTTP `409`였습니다. 스레드마다 Aegra 최초 실행과 재개 실행이 하나씩 존재했습니다. 임대가 만료된 워커의 재시도는 같은 실행 ID를 사용합니다. 취소는 원격 중단 확인 후 확정하며, 확인이 지연돼 `503`을 받으면 SSE 또는 실행 조회로 결과를 확인합니다.

단일 사례는 `--case worker-cancel` 등으로 선택합니다. API 확인은 `kubectl -n agent-lab port-forward svc/agent-api 18400:8000`, 실험 환경 전체 삭제는 `kind delete cluster --name jyje-agent-lab`입니다. 이 구성은 내부 실험용이며 Aegra 인증은 `noop`입니다. 단일 노드와 단일 PostgreSQL·Redis의 장애 복구는 검증 범위에서 제외했습니다.

### kind에서 외부 Langfuse 연동

[Helm 추가 설정](charts/agent/values-kind-langfuse.yaml)으로 위 애플리케이션 Pod 4개를 클러스터 외부의 Langfuse Web·AI Gateway에 연결했습니다. [재현 가이드](docs/gateway-langfuse-ko.md#kind에서-외부-langfuse-연동)에 기존 서비스 주소와 Kubernetes Secret 설정, 별도 로컬 Compose 실험 절차를 정리했습니다. Docker 이미지는 로컬 캐시를 재사용했고 호스트에서 `llama-server`로 Qwen2.5-0.5B-Instruct를 실행했습니다.

대화 두 턴은 한 세션에서 별도 트레이스로 기록됐습니다. 각각 `POST /runs → agent.run → aegra.chat → GENERATION`으로 연결됐고 Gateway 호출은 턴당 1건이었습니다(총 3,624토큰과 3,647토큰). 워크플로우는 `normalize_text`와 `llm_review`를 포함해 관측 5건이었고 검토 단계에 추론 1건(총 74토큰)이 연결됐습니다. 모델은 입력 문장을 그대로 반환했습니다. 별도 승인형 워크플로우에서는 모델 호출 없이 `agent.approval`을 포함해 관측 3건을 확인했습니다.

| 장애 조건 | 정상 응답까지 | Langfuse와 실행 API에서 확인한 결과 |
| --- | ---: | --- |
| Web 일시정지 | 6.48초 | 중단 중 승인·재개가 완료되고 복구 후 관측 3건이 모두 조회됐습니다. |
| 검토 중 Gateway 일시정지 | 2.82초 | 같은 실행이 추론 1건으로 완료됐습니다. |
| 재시도 종료까지 Gateway 중단 | 2.92초 | 실행과 검토 스팬에 오류가 기록됐고 추론은 0건이었습니다. 새 실행은 성공했고 기존 실패 기록은 유지됐습니다. |
| Web 종료 후 재시작 | 12.18초 | 기존 워크플로우 트레이스를 다시 조회했고 새 대화 트레이스도 수집했습니다. |

시간은 일시정지 또는 종료 명령이 끝난 시점부터 헬스 체크 성공까지 의도한 중단 시간을 포함한 단일 측정값입니다. 복구 시간 보장과 장기 장애 시 관측 데이터 보존은 별도 검증이 필요합니다.

### 데이터 저장소 고가용성과 트레이스 보존

[HA 설정](charts/agent/values-ha.yaml)은 FastAPI와 Aegra를 PostgreSQL·Redis의 고정 쓰기 주소에 연결합니다. OTel Collector를 켜면 복제본별 영속 큐가 Langfuse 장애 후 전송을 재시도합니다. kind 실험에서는 기존 애플리케이션·PostgreSQL·Redis·Langfuse 이미지를 재사용하고 CloudNativePG·HAProxy·Collector를 추가했습니다. [설정과 재현](docs/kind-ha-ko.md)

| 장애 | 실측 | 워크플로우 결과 |
| --- | ---: | --- |
| PostgreSQL 주 Pod 삭제, 종료 유예 15초 | 17.62초 | 승격 후 승인·재개와 SSE 재연결 6.68초 |
| Redis 주 서버의 클라이언트 처리 일시정지 | 5.44초 | 주 서버가 멈춘 동안 새 워크플로우 완료. 이후 기존 실행 승인·재개와 SSE 재연결 0.24초 |
| Langfuse Web 중단 중 Collector Pod 2개 교체 | 332.29초 | 복구 후 기존 트레이스에 승인 관측 3건을 중복 없이 조회 |

단일 kind 노드에서 프로세스와 Pod 장애를 주입했습니다. 큐 보존은 Collector가 수락한 애플리케이션 스팬에 적용되며 쓰기 가능한 볼륨이 필요합니다. Redis 복제는 비동기입니다. [배포 시 제한](docs/kind-ha-ko.md)

## 터미널

Typer CLI는 SDK를 직접 실행합니다. 대화형 Ink TUI는 실행 중인 FastAPI에 연결합니다. 기본 주소 `http://127.0.0.1:8000`은 TUI 프로세스의 `AGENT_API_URL`로 변경합니다.

```sh
uv run agent-workbench chat --provider fake "Count words in one two three"
pnpm --filter @workbench/tui start
```

## 데스크톱

[Tauri 사전 요구사항](https://v2.tauri.app/start/prerequisites/)을 설치하고 대상 OS와 CPU 아키텍처에서 실행합니다. Tauri 개발 모드가 Vue를 같은 포트에 띄우므로, 이미 실행 중인 Vue 개발 서버는 먼저 종료합니다.

```sh
pnpm build:sidecar
pnpm --filter @workbench/tauri tauri dev
pnpm --filter @workbench/tauri tauri build
```

빌드한 기기에서 결과를 검사합니다. `sidecar`는 패키징된 API로 FakeLLM 대화, 재시작 후 워크플로우 승인, 종료를 확인합니다. `install`은 DMG 또는 NSIS 번들을 임시 폴더에 설치하고 앱을 실행해 로컬 API가 뜨는지, 강제 종료 후 남는 프로세스가 없는지 확인합니다. 두 검사 모두 임시 홈 폴더를 사용합니다.

```sh
uv run --group sidecar python -m scripts.check_desktop sidecar
uv run --group sidecar python -m scripts.check_desktop install
```

Next.js가 기본 웹이고 Vue·Tauri가 기본 설치형 앱입니다. CI는 GitHub 표준 호스팅 러너와 공식 `actions/*` 액션을 사용합니다. 공개 저장소의 표준 러너 실행 시간은 무료이며 저장량은 [GitHub 과금 기준](https://docs.github.com/en/actions/concepts/billing-and-usage)을 따릅니다. 데스크톱 워크플로우는 macOS ARM64에서 수동 실행(`workflow_dispatch`)으로 검사하며(GitHub 호스팅 macOS 러너 대기열 타임아웃으로 자동 트리거는 [#12](https://github.com/jyje/agent/issues/12)에서 추적하며 일시 중단함), `windows`를 선택하면 Windows x64도 검사합니다. 설치 파일은 14일간 보관합니다. 두 환경 모두 [GitHub Actions](https://github.com/jyje/agent/actions/runs/50560387804)에서 빌드·설치·실행 검사를 통과했습니다. 설치 파일 서명과 공증은 남아 있습니다. [Desktop 워크플로우](.github/workflows/desktop.yml)

Tauri는 Vue 웹과 동일한 shadcn-vue AI Elements를 포함한 Vue + Vite 빌드 `apps/ui/vue/dist`를 번들링합니다. 앱이 시작되면 Vue가 Rust의 `local_api`를 호출합니다. 이 명령은 내장 FastAPI 사이드카를 띄우고 루프백 포트와 실행별 토큰을 반환합니다. Vue 웹은 `/api`를 통해 공용 API에 연결됩니다. [Tauri Vite 연동](https://v2.tauri.app/start/frontend/vite/)

## 개발

로컬 Docker Compose에서 실제 Rust Gateway와 결정론적 모델 업스트림을 실행하고, 모델 세 경로와 도구·승인 트레이스를 재현할 수 있습니다. [Compose 스모크 테스트](docs/gateway-langfuse-ko.md#격리된-compose-랩)

HTTP 스키마 변경 후 `pnpm generate:api`로 TypeScript 타입을 다시 생성합니다. 실행 수명, 클라이언트 연결 방식, 저장 범위는 [아키텍처 문서](docs/architecture-ko.md)를 참고하세요.

README는 [centered-readme](https://github.com/jyje/skills/tree/main/centered-readme)를 적용했습니다. 실행 가이드와 아키텍처 문서는 [template-pilot-ai-python](https://github.com/jyje/template-pilot-ai-python)을 참고했고, 로고는 [jyje/image-system](https://github.com/jyje/image-system/tree/main/assets/brand)에서 가져왔습니다.

## 저장소 작업

에이전트 스킬은 `.claude/skills`에 있고, `.agents`는 같은 폴더를 가리키는 심볼릭 링크입니다. [Git Commit Helper](.claude/skills/git-commit-helper/SKILL.md)는 변경을 관심사별로 나누고 gitmoji 형식의 커밋 메시지를 작성합니다. [centered-readme](.claude/skills/centered-readme/SKILL.md)와 [python-lint](.claude/skills/python-lint/SKILL.md)는 [jyje/skills](https://github.com/jyje/skills)에서 가져왔습니다. `.claude`의 나머지 파일은 로컬에만 둡니다.
