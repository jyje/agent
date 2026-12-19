# 로드맵과 저장소 구성

[English](roadmap.md) / [한국어](roadmap-ko.md) / [홈](../README-ko.md)

## 코드 배치 기준

| 경로 | 역할 | 검증 |
| --- | --- | --- |
| `core/` | 공개 Python SDK, 공급자 팩토리, 에이전트, 도구, 그래프 | `tests/core/`에서 모델 동작과 프레임워크 시나리오 검증 |
| `apps/api/fastapi/` | HTTP 계약, 실행 수명, SSE, 데스크톱 사이드카 진입점 | `tests/api/`에서 ASGI 응답과 이벤트 검증 |
| `apps/cli/` | SDK를 직접 호출하는 Typer 앱. | `tests/cli/`에서 명령, 출력, 종료 코드, 승인 입력 검증 |
| `apps/ui/` | HTTP 계약을 사용하는 Next.js, Vue, Tauri, Ink TUI | 빌드와 화면별 대표 워크플로 검증 |
| `examples/` | 실행 가능한 LangChain·LangGraph·Deep Agents 단건 예제 | FakeLLM으로 스트리밍과 일반 응답 예제 검증 |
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
- [ ] Helm 배포에서 외부 Langfuse Web·Gateway 주소와 자격 증명을 설정하고 장애 복구를 검증합니다.
- [x] Aegra 실행 모드를 추가하고 Compose에서 ID 매핑, 승인·반려, SSE 재연결을 검증합니다. [재현 방법](../README-ko.md#실행-모드)
- [x] FastAPI 실행 상태와 SSE revision을 PostgreSQL에 저장합니다. Compose에서 API 재시작·복제본 전환 후 승인 대기 실행 복구와 동시 승인을 검증합니다. [재현 방법](../README-ko.md#fastapi-재시작과-복제본-전환)
- [x] FastAPI 장애 시 Aegra 전달 전, 실행 ID 저장 전, 실행 중 복구를 검증합니다. [재현 방법](../README-ko.md#승인-전달-중과-실행-중-복구)
- [x] Compose에서 승인 대기·실행 중에 Aegra와 Redis를 각각 재시작하고 SSE 재생과 중복 승인 처리를 검증합니다. [재현 방법](../README-ko.md#aegra와-redis-재시작)
- [x] Next.js와 FastAPI 배포 이미지를 각각 빌드하고 웹 Compose에서 승인과 SSE 재연결을 검증합니다. [재현 방법](../README-ko.md#배포용-웹-compose)
- [x] 새 Compose 프로젝트에서 배포 이미지와 Aegra를 연결하고 복제본 승인, SSE 재생, 의존 서비스 재시작 후 복구를 검증합니다. [재현 방법](../README-ko.md#배포용-웹과-aegra-연동)
- [x] 별도 Langfuse Compose를 빈 볼륨에서 시작하고 배포용 API 이미지로 Gateway 세 경로와 트레이스 연결을 검증합니다. [재현 방법](gateway-langfuse-ko.md#격리된-compose-랩)
- [ ] FastAPI 복제본 환경에서 부하 상황의 취소와 접근 권한을 검증합니다.
- [ ] Helm 차트를 만들고 공유 영속 상태를 사용해 API 또는 워커 장애 후 복구를 검증합니다.
- [x] macOS와 Windows 데스크톱 번들을 빌드·설치·실행하는 공통 검사와, 두 OS에서 이를 실행하는 [워크플로우](../.github/workflows/desktop.yml)를 추가했습니다. macOS ARM64에서 검사를 통과했습니다. [명령](../README-ko.md#데스크톱)
- [ ] Windows x64에서 데스크톱 워크플로우를 처음 실행해 발견한 문제를 고칩니다. 설치 파일에 서명과 공증을 적용합니다.
- [x] `apps/ui/tui/`에 공통 HTTP API를 사용하는 Ink TUI를 추가했습니다. Typer는 스크립트와 단건 실행을 위한 직접 SDK 진입점입니다.
- [x] OpenAI 호환과 Anthropic 호환 게이트웨이 어댑터를 추가했습니다.
- [x] 종속성 기반 DAG To-do 미들웨어(`DagTodoMiddleware`)를 도입하고, Next.js·Vue 워크벤치와 갤러리 전반에서 공통 `진행도(Progress)` 아티팩트(DAG·점선 꺾은 화살표 리스트 뷰)와 자동 재생 제어를 재사용하도록 통합했습니다.
- [x] OpenAI·Anthropic·Google AI(Gemini) 다중 API 공급자를 고유한 수정 가능 이름으로 앱 폴더에 영구 저장하고, 신뢰된 사설 LAN 기기 로그인 저장 및 세션 열기 시 자동 재연결을 지원합니다.
- [x] 영구 세션 제어(인라인 이름 변경·고정·검색·삭제), SQLite·PostgreSQL 체크포인트 기반 세션 포크(원본 세션 연결 포함), 3단 응답 메타데이터(응답시간·TTFT·TPS·토큰·추론 강도)를 추가했습니다. [설계 문서](telemetry-and-checkpoints-ko.md)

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
