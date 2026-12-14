# Agent task dependencies

Agent Orbit snapshots carry task progress and a versioned dependency plan. The public Python models live in `agent_workbench_core.workflow_plan` and use Pydantic data. Adapter and transport code live outside that module.

- `WorkflowTask` contains a caller-assigned UUID, content, and progress. Keep the same UUID through renames, reordering, and progress updates.
- `WorkflowPlan` contains task IDs, dependency edges, and `plan_revision`. An edge from A to B means B depends on A. The revision advances when task membership or dependencies change. Progress and title changes with stable IDs keep the plan revision.
- `WorkflowPlan.revise(tasks, update)` checks duplicate and missing IDs, duplicate edges, self-dependencies, cycles, and the expected plan revision. It returns a versioned plan suitable for persistence with the task snapshot.

## Adapter contract

Use the ordinary chat creation API, `POST /runs`. An agent with stable IDs can submit `workflow_tasks`. Deep Agents continues to use its standard `write_todos` input. The API adapter projects its progress onto Workbench task IDs. A unique, unchanged item name can keep its ID across status and position changes. If the adapter cannot identify an item unambiguously, it allocates a new ID and removes any dangling edges. Send explicit IDs when a rename must keep its dependencies.

For example, a runner opening a continuation of a completed chat turn can submit this plan change alongside the next real input.

```json
{
  "kind": "chat",
  "thread_id": "<thread UUID>",
  "prompt": "Review the updated plan.",
  "workflow_plan_update": {
    "expected_plan_revision": 2,
    "dependencies": [
      { "from_task_id": "<review task UUID>", "to_task_id": "<draft task UUID>" }
    ]
  }
}
```

Dependencies in an update are a complete replacement. A stale revision returns HTTP 409. An invalid graph returns HTTP 422. A continuation inherits the preceding turn's task IDs and plan before applying its update. Explicit-ID producers can submit `workflow_tasks` and the plan update together. The API applies graph edits when creating a turn.

## Streaming and replay

Each run snapshot carries `workflow_tasks` and `workflow_plan` alongside the standard `todos`. The outer SSE `revision` orders the run events. The inner `plan_revision` identifies the dependency topology. Store the whole snapshot for historical playback so nodes, progress, and edges remain tied to the same event.

Next.js and Vue both render the serialized plan with the same DAG projection. A task without dependency information appears as an independent node. The graph tracks planning and progress. Execution policies such as scheduling, parallel starts, and approval gates belong to the runtime handling the work.

## Execute a plan

A producer can submit an existing plan for execution through `POST /runs` with `kind: "pipeline"` and `workflow_execution`. Supply the exact plan revision, its tasks, and one entry in `steps` per stable task UUID. Each entry names a registered handler and supplies its JSON inputs. Each submission runs a fixed plan revision from the beginning. Deep Agents can keep using `write_todos` while the caller decides when to submit its plan and which handlers to use.

The Python SDK exposes `WorkflowExecution`, `TaskContext`, and `build_workflow_executor(handlers)` in `agent_workbench_core.workflow_execution`. Register async functions that accept a `TaskContext` and return a JSON value. Each handler receives its own inputs and the completed outputs of its immediate predecessors, keyed by task UUID. Compile the graph and invoke it with `{"execution": spec.model_dump(mode="json")}`. Use `WORKFLOW_RECURSION_LIMIT` in the LangGraph invocation config for plans up to the API limit of 100 tasks.

LangGraph runs each set of ready tasks concurrently and commits their outputs at the end of the superstep. The next set starts after that commit. A task with multiple predecessors runs once after all its predecessors succeed. If a handler fails, independent tasks can still complete, blocked descendants are marked skipped, and the run reports failure.

FastAPI direct mode and Aegra register the same executor and handler catalog. Clients can select entries from that catalog through the API. Additional handlers are registered by the host application. Planned executions publish node status and logs in SSE and store the JSON results under `workflow_results`. The Gallery Workflow scenario **Execute a workflow plan** submits the four-node example to the configured API. It renders the streamed statuses and stores the snapshots for replay.

## Approve a workflow from chat

In local FakeLLM mode, send `Plan and run a text review: Verify these words` in either web workbench. Deep Agents calls its standard `write_todos` tool and then `propose_workflow` to bind the to-do items to registered tasks. The proposal adapter resolves temporary list positions to stable task UUIDs and checks the latest list and dependencies before requesting approval. Plain to-do lists remain planning state.

Check the proposed operations in the conversation and select **Approve**. The existing approval API runs the frozen plan using the same run and product thread IDs. The chat DAG keeps its horizontal default and shows actual SSE transitions. Select a node to see its logs and JSON result. On completion the agent checkpoint records the updated to-dos and the execution result for the next turn. **Reject** closes the approval without starting any task, and the conversation can continue.

The bundled agent proposes the registered text operations `normalize_text`, `count_words`, `uppercase`, and `collect`. Other operations require their own registered handlers and proposal adapter. Both the in-process and Aegra-backed execution modes use the same approval contract.
