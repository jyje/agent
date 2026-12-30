# 아키텍처

[English](architecture.md) / [한국어](architecture-ko.md) / [홈](../README-ko.md)

## 구성과 책임

```mermaid
flowchart LR
    NX["Next.js"] -->|"동일 출처 /api"| DEV["로컬 FastAPI"]
    VU["Vue 웹"] -->|"동일 출처 /api"| DEV
    INK["Ink TUI"] -->|"HTTP / SSE"| DEV
    TA["Vue를 담은 Tauri"] -->|"토큰 인증 루프백 HTTP"| SC["FastAPI 사이드카"]
    DEV --> CORE["Python SDK"]
    SC --> CORE
    CLI["Typer CLI"] -->|"SDK 직접 호출"| CORE
    CORE --> LG["LangGraph 파이프라인"]
    CORE --> DA["Deep Agents 대화"]
```

- `core/`는 `agent-workbench-core` 패키지로 빌드됩니다. 파이프라인 그래프, 대화 에이전트와 도구, 체크포인터 설정을 포함합니다. FastAPI는 SDK를 가져와 호출하고 HTTP와 실행 수명을 관리합니다.
- `apps/api/fastapi/main.py`는 공통 API 앱을 정의합니다. 데스크톱용 `sidecar.py`는 같은 앱을 사용 가능한 루프백 포트에서 띄웁니다. Tauri가 실행별 토큰을 제공하며, Vue는 `/health`가 응답한 뒤 입력창을 활성화합니다.
- `packages/api-client`는 JSON 요청, SSE, 현재 대화 상태를 관리합니다. 두 웹 앱 모두 공식 레지스트리의 Message Scroller, Message, Bubble, Input Group으로 같은 응답 형식을 렌더링합니다. 모델 응답은 표를 포함한 Markdown으로 렌더링하며, Next.js는 [Streamdown](https://streamdown.ai), Vue는 [Comark](https://comark.dev)를 사용합니다. 두 앱 모두 레지스트리의 Code Block과 공용 `typeset.css`를 씁니다. 원시 HTML은 `<br>` 같은 안전한 서식 태그만 남기므로 스크립트, 이벤트 핸들러, 인라인 스타일은 화면에 적용되지 않습니다. 이미지는 HTTPS 주소에서 불러옵니다. YouTube 주소를 이미지 문법(`![제목](https://youtu.be/…)`)이나 `<iframe>`으로 쓰면 sandbox를 적용한 youtube-nocookie.com 플레이어로 표시하고, 그 밖의 프레임은 제거합니다. [shadcn/ui AI Elements](https://ui.shadcn.com/docs/ai-elements), [shadcn-vue Chat](https://www.shadcn-vue.com/docs/ai-elements/chat)

[서드파티 고지](third-party-notices.md)

## 실행 수명

| 경로 | 동작 |
| --- | --- |
| `POST /runs` | 실행을 생성하고 선택한 런타임을 시작합니다. |
| `GET /runs/{id}` | 최신 실행 스냅샷을 반환합니다. |
| `GET /runs/{id}/events` | 스냅샷을 revision 순서로 전송하고 `Last-Event-ID`를 받습니다. |
| `POST /runs/{id}/resume` | 대기 중인 실행에 승인 또는 거절을 전달합니다. |
| `POST /runs/{id}/cancel` | 실행 중이거나 대기 중인 작업을 취소합니다. |
| `GET /runs/{id}/observability` | 실행의 스팬 트리, 토큰 합계, 평가 상태를 반환합니다. |
| `POST /runs/{id}/feedback` | 실행별 평가를 저장하고 설정 시 Langfuse로 동기화합니다. |
| `GET /sessions` | 현재 사용자의 영속 세션 목록, 평가, 누적 토큰·평가 통계를 반환합니다. |
| `POST /auth/session` | 설정된 접근 토큰을 검증해 `HttpOnly` 세션 쿠키를 발급합니다. |
| `GET /auth/oidc/login`, `GET /auth/oidc/callback` | OpenID Connect 공급자로 로그인합니다. [OIDC](oidc-ko.md)를 켰을 때만 있습니다. |
| `POST /auth/guest` | 아무것도 저장하지 않는 [게스트 보기](oidc-ko.md#게스트-보기)를 시작합니다. 켰을 때만 쓸 수 있습니다. |
| `POST /auth/logout` | 현재 세션 쿠키를 폐기합니다. |
| `GET /health` | API 준비 상태를 반환합니다. |

파이프라인은 초안을 만든 뒤 LangGraph 인터럽트에서 대기하고, 사용자의 결정으로 재개됩니다. 완료된 대화의 `thread_id`를 보내면 후속 질문이 같은 스레드에서 이어집니다. 각 턴은 고유한 실행 ID를 받습니다. 영속 저장소(직접 모드의 SQLite, Aegra 모드의 PostgreSQL)를 사용하는 SSE는 저장한 revision을 순서대로 재생합니다. 메모리 전용 모드(`AGENT_STATE_PATH=none`)에서는 여러 revision을 합칠 수 있습니다. Next.js는 작은 SSE 이벤트를 즉시 전달하도록 프록시 응답 압축을 비활성화했습니다.

## 로컬 상태

Next.js와 Vue 웹은 같은 브라우저의 `HttpOnly` `agent_session` 쿠키를 통해 동일 사용자의 실행을 공유하며, 다른 브라우저·기기나 설정된 사용자(접근 토큰 또는 [OIDC](oidc-ko.md)) 간에는 세션·실행·승인·관측 접근을 분리합니다. Tauri는 실행별 사이드카 토큰으로 인증되는 별도 FastAPI 프로세스를 시작합니다. 직접 실행 모드는 실행 스냅샷, SSE revision, LangGraph 체크포인트, 민감 정보를 제외한 스팬, 평가를 SQLite(기본 `~/.jyje/agent/state.sqlite3`, `AGENT_STATE_PATH`로 변경 가능)에 저장합니다. API 재시작 시 진행 중이던 실행은 실패로 정리하고, 승인 대기 상태와 대화 체크포인트는 그대로 복구합니다. Aegra 모드에서는 `AGENT_RUN_DATABASE_URL`을 설정하면 제품 실행 상태를 PostgreSQL에 저장합니다. 기본 대화 모델을 사용하려면 모델 자격 증명과 네트워크 연결이 필요합니다.

## Aegra 실행

FastAPI는 시작할 때 실행 모드를 선택합니다. `aegra` 모드에서는 LangGraph SDK를 통해 `core/`에서 등록한 그래프를 실행합니다. Aegra는 PostgreSQL 체크포인터를 제공하고, Compose 실습 환경은 Redis를 스트림 브로커로 사용합니다. 두 모드에서 제품 API의 요청과 스냅샷 스키마는 같습니다. [Aegra API](https://github.com/aegra/aegra/tree/main/libs/aegra-api)

제품 스레드 ID를 Aegra 스레드 ID로 사용합니다. 파이프라인이 멈추면 FastAPI가 Aegra 체크포인트에서 승인 요청을 읽습니다. 재개할 때는 같은 스레드에서 새 Aegra 실행을 만들고 제품 실행 ID를 유지합니다.

공유 저장소를 사용하면 FastAPI는 한 PostgreSQL 트랜잭션에서 `workbench.runs`를 갱신하고 해당 revision을 `workbench.run_events`에 추가합니다. 갱신은 이전 revision이 일치할 때만 성공하므로 동시에 승인해도 재개는 한 번만 요청됩니다. 어느 복제본에서든 `Last-Event-ID` 이후 저장된 revision을 재생할 수 있습니다.

`AGENT_AEGRA_RECOVERY=1`이면 승인 결정과 작업 ID도 같은 트랜잭션에 저장합니다. API 복제본은 작업을 전달하거나 상태를 조회하는 동안 PostgreSQL 세션 advisory lock을 유지합니다. 복제본이 중단되면 다른 복제본이 해당 작업을 가져갑니다. Aegra 실행 설정의 작업 ID에 대한 고유 인덱스가 전달 재시도 시 중복 실행을 막습니다. 이미 Aegra가 받은 작업은 같은 ID로 찾아 상태를 확인하고, 최종 체크포인트 결과를 제품 SSE 이벤트로 기록합니다.

이 복구 경로는 Aegra 0.13.3과 공유 PostgreSQL을 사용합니다. FastAPI가 시작 시 Aegra의 `public.runs` 테이블에 고유 인덱스를 생성하므로 DB 역할에 해당 권한이 필요합니다. Compose에서는 PostgreSQL을 계속 실행하면서 FastAPI, Aegra, Redis를 각각 중단하는 시나리오를 검증했습니다. Aegra worker가 종료되면 lease 만료 후 브로커를 사용하는 worker가 같은 실행을 다시 가져갑니다. [의존 서비스 재시작 테스트](../README-ko.md#aegra와-redis-재시작)

[Compose 재시작과 복제본 전환 테스트](../README-ko.md#fastapi-재시작과-복제본-전환)

[Langfuse Gateway 추론과 OTLP 관측 설계](gateway-langfuse-ko.md)

## Kubernetes 배포 목표

[Helm 차트](../charts/agent/)는 FastAPI와 워커를 포함한 Aegra를 서로 다른 Deployment로 관리합니다. 각 Deployment에 준비 상태 검사, PodDisruptionBudget과 호스트 분산 규칙을 적용합니다. Aegra 초기화 컨테이너는 PostgreSQL advisory lock으로 마이그레이션을 직렬화합니다. FastAPI는 Aegra가 준비된 뒤 시작합니다. 웹 배포는 별도입니다.

[단일 노드 kind 실험](../README-ko.md#kind에서-helm-검증)은 로컬 StatefulSet과 PVC를 사용합니다. 외부 저장소를 사용하려면 `local.enabled=false`로 설정하고 같은 네임스페이스에 `DATABASE_URL`과 `REDIS_URL` 키를 가진 Secret을 생성해 `connectionSecret`에 이름을 지정합니다. 외부 저장소 구성은 템플릿 렌더링만 검증했습니다.

## 검증

각 UI의 파이프라인에서 초안 표시, 승인, 완료 결과를 확인할 수 있습니다. 파이프라인은 모델 키 없이 동작합니다. 대화 경로는 단어 수 도구 호출과 같은 스레드에서의 후속 질문으로 확인합니다. HTTP 계약 변경 후에는 `pnpm generate:api`를 실행합니다.
