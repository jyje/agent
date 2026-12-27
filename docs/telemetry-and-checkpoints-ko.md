# 응답 메타데이터, 체크포인트 및 세션 포크 설계

[English](telemetry-and-checkpoints.md)

이 문서는 `jyje/agent`에서 실행 종료 시점의 응답 메타데이터(응답 시간, TTFT, TPS, 토큰, 호출 수, 추론 강도)를 수집·표시하는 방식과, LangGraph SQLite 체크포인트 기반 세션 포크(Fork) 구조를 설명합니다.

## 1. 3단계 점진적 메타데이터 표시

대화 흐름의 가독성을 해치지 않으면서 상세 성능 지표를 확인할 수 있도록 3단계 구조를 사용합니다.

1. **인라인 요약 (메시지 하단 액션 바 오른쪽)**
   - 형식: `공급자 · 모델 · 응답시간 · 토큰` (예: `OpenAI Codex · gpt-6-luna · 2.4s · 480 tok`).
   - 모델 식별과 체감 속도·토큰 규모를 한눈에 확인할 수 있습니다.
2. **호버 카드 (메타데이터 배지에 마우스 오버 / 포커스)**
   - 화면을 벗어나지 않고 상세 성능 지표를 확인합니다.
     - `Provider` / `Model` (추론 강도 설정 시 `effort` 함께 표시)
     - `Latency`: 전체 실행 소요 시간
     - `TTFT`: 첫 토큰 도달 시간(Time to First Token)
     - `Speed`: 초당 출력 토큰 속도(`output_tokens / max(latency - ttft, 1ms)`)
     - `Tokens`: `입력 / 출력 (합계)`
     - `Calls`: 모델 호출 수 및 도구 실행 수
     - `Checkpoint`: 해당 턴에 저장된 LangGraph 체크포인트 단축 ID
   - 배지를 클릭하면 관측성(Observability) 화면에서 해당 트레이스로 바로 이동합니다.
3. **관측성(Observability) (`Sessions`, `Traces`, `Spans`)**
   - 전체 스팬 워터폴, 트레이스별 `latency_ms`·`ttft_ms`·`tps`, 토큰 합계, 오류, 사용자 피드백(`도움이 됨` / `도움이 안 됨`)을 영구 보관하고 조회합니다.

## 2. 트레이스 종료 시 메타데이터 처리 방식

`apps/api/fastapi/main.py`의 `execute_graph`는 다음 순서로 메타데이터를 확정합니다.

1. **시작 시각 기록**: 그래프 실행 직전에 `started = time.perf_counter()`를 기록합니다.
2. **첫 토큰 시각 기록**: 스트리밍 중 최초의 비어 있지 않은 `AIMessageChunk.text`가 도착할 때 `first_token_at`을 1회 기록합니다.
3. **종료 집계**: 최종 터미널 `Snapshot` 이벤트를 발행하기 직전에 `_collect_run_metrics`가 `RunMetrics`를 계산합니다.
   - OpenTelemetry 스팬(`summarize_usage`)에서 `input_tokens`, `output_tokens`, `total_tokens`, `calls`를 집계합니다.
   - `latency_ms`, `ttft_ms`, `tps`를 계산하고 `tool_calls`와 요청 헤더의 `effort`를 함께 기록합니다.
4. **스냅샷 단일 저장**: `metrics`와 `checkpoint_id`를 `Snapshot`에 직접 담아 SQLite `runs` 테이블에 저장하고 마지막 SSE 프레임으로 전송합니다. 따라서 UI는 추가 API 요청 없이 즉시 메타데이터를 표시하고, 재시작 후에도 그대로 복원합니다.

### 테스트 작업 공간

Gallery의 Tests 탭은 `X-Agent-Workspace: tests` 헤더를 보냅니다. 이 실행은 사용자마다 별도의 소유자로 저장되어 해당 탭의 관측성 화면에만 나타납니다. 오프라인 모델만 허용하고, 스팬을 외부 수집기로 내보내지 않습니다. 탭에서 **New session**을 누르면 지워집니다.

## 3. 체크포인트 및 세션 포크

### 저장 구조

Direct 모드는 동일한 SQLite DB 안에 제품 실행 상태(`runs`, `session_meta`)와 LangGraph 체크포인트(`core/src/agent_workbench_core/checkpoints.py`)를 함께 영구 저장합니다.

- `lg_checkpoints`: `(thread_id, checkpoint_ns, checkpoint_id)` 기준 체크포인트 및 부모 체인
- `lg_blobs`: `(thread_id, checkpoint_ns, channel, version)` 기준 채널 상태 블롭
- `lg_writes`: `(thread_id, checkpoint_ns, checkpoint_id, task_id, idx)` 기준 태스크 쓰기 기록

각 턴이 완료될 때 `Snapshot.checkpoint_id`에 해당 `thread_id`의 최신 루트 체크포인트 ID를 기록합니다.

### 세션 포크 흐름 (`POST /sessions/{thread_id}/fork`)

사용자는 사이드바 세션 `...` 메뉴의 **세션 포크** 또는 각 응답 하단의 **여기서 포크** 버튼으로 특정 시점에서 새 세션을 분기할 수 있습니다.

1. `SqliteRuns.fork_session`이 원본 스레드의 실행 목록을 지정한 `run_id`까지(미지정 시 전체) 순서대로 조회합니다.
2. `SqliteCheckpointSaver.fork_thread`가 대상 턴의 `checkpoint_id`까지 `parent_checkpoint_id` 체인을 따라가며 `lg_checkpoints`, `lg_blobs`, `lg_writes`를 새 `thread_id`로 복제합니다.
3. 선택된 `runs` 스냅샷들을 새 실행 ID와 새 `thread_id`로 복제하고, `session_meta`에 `"<원본 제목> (fork)"` 제목을 등록합니다.
4. 포크된 세션에서 이어서 대화하면 원본 세션을 전혀 변경하지 않고 해당 체크포인트 시점의 메모리·도구 상태에서 독립적으로 분기합니다.
5. 세션 삭제(`DELETE /sessions/{thread_id}`) 시 `runs`, `run_spans`, `session_meta`와 함께 해당 스레드의 `lg_*` 체크포인트도 일괄 정리됩니다.
