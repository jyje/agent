# Response Telemetry, Checkpoints, and Session Forking

[한국어](telemetry-and-checkpoints-ko.md)

This document describes how `jyje/agent` captures run-end response metadata (latency, TTFT, TPS, token usage, calls, reasoning effort) and implements durable LangGraph checkpointing and session forking.

## 1. Three-Tier Response Metadata

To keep the conversation stream legible while exposing full performance diagnostics, response metadata follows a three-tier progressive disclosure model:

1. **Inline summary (below each assistant message)**
   - Format: `Provider · Model · Latency · Tokens` (e.g. `OpenAI Codex · gpt-6-luna · 2.4s · 480 tok`).
   - Shows model identity, perceived speed, and token volume at a glance without cluttering the chat flow.
2. **Hover card (on the inline metadata pill)**
   - Shows detailed structured metrics without leaving the conversation:
     - `Provider` and `Model` (plus `effort` when reasoning effort is configured)
     - `Latency`: total wall-clock run duration
     - `TTFT`: Time to First Token (time until the first non-empty streamed output chunk)
     - `Speed`: output tokens per second (`output_tokens / max(latency - ttft, 1ms)`)
     - `Tokens`: `input / output (total)`
     - `Calls`: model call count and tool execution count
     - `Checkpoint`: short ID of the saved LangGraph checkpoint for that turn
   - Clicking the metadata pill opens Observability focused on that trace.
3. **Observability view (`Sessions`, `Traces`, `Spans`)**
   - Persists full span waterfalls, trace-level `latency_ms`, `ttft_ms`, `tps`, token totals, errors, and user feedback (`Helpful` / `Not helpful`).

## 2. How Trace-End Metadata Is Processed

During `execute_graph` in `apps/api/fastapi/main.py`:

1. **Start timer**: `started = time.perf_counter()` is recorded when graph execution begins.
2. **First token timestamp**: On the first non-empty `AIMessageChunk.text`, `first_token_at` is captured once.
3. **Terminal aggregation**: Before emitting the final terminal `Snapshot` SSE event, `_collect_run_metrics` computes `RunMetrics`:
   - Aggregates `input_tokens`, `output_tokens`, `total_tokens`, and `calls` from the run's OpenTelemetry spans via `summarize_usage`.
   - Calculates `latency_ms`, `ttft_ms`, and `tps`.
   - Records `tool_calls` and the request's `effort`.
4. **Single-source persistence**: `metrics` and `checkpoint_id` are stored directly on `Snapshot` in SQLite (`runs` table) and streamed in the terminal SSE frame, so the UI renders complete metadata immediately with zero follow-up requests and restores it cleanly after restarts.

### Test Workspace

The Gallery Tests tab sends `X-Agent-Workspace: tests`. Its runs belong to a separate owner per user, so they appear only in that tab's own observability panel. They accept the offline model only, and their spans are never exported to an external collector. **New session** in the tab removes them.

## 3. Durable Checkpoints and Session Forking

### Storage Model

Direct mode persists LangGraph state in `SqliteCheckpointSaver` (`core/src/agent_workbench_core/checkpoints.py`) alongside the product `runs` and `session_meta` tables in the same SQLite database:

- `lg_checkpoints`: checkpoint metadata and parent chain keyed by `(thread_id, checkpoint_ns, checkpoint_id)`
- `lg_blobs`: versioned channel payloads keyed by `(thread_id, checkpoint_ns, channel, version)`
- `lg_writes`: pending task writes keyed by `(thread_id, checkpoint_ns, checkpoint_id, task_id, idx)`

At the end of each completed turn, `Snapshot.checkpoint_id` records the latest root checkpoint ID for that `thread_id`.

### Forking a Session (`POST /sessions/{thread_id}/fork`)

A user can fork either an entire session (from the sidebar `...` session menu) or a specific historical turn (from the per-message **Fork from here** button):

1. `SqliteRuns.fork_session` selects all runs in the source thread up to `run_id` (inclusive), or all runs if `run_id` is omitted.
2. `SqliteCheckpointSaver.fork_thread` walks the `parent_checkpoint_id` ancestry up to the target run's `checkpoint_id` and clones those `lg_checkpoints`, `lg_blobs`, and `lg_writes` rows into a brand-new `thread_id`.
3. The selected `runs` snapshots are cloned with fresh run IDs under the new `thread_id`, and a new `session_meta` row is created (`"<title> (fork)"` unless a custom title is supplied).
4. Future turns in the forked session continue from that exact LangGraph checkpoint state without mutating the original thread.
5. Deleting a session (`DELETE /sessions/{thread_id}`) deletes its `runs`, `run_spans`, `session_meta`, and `lg_*` checkpoint rows atomically.
