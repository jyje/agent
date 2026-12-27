import { pipelineStageLabels, pipelineStages, type PipelineStageState } from "./workspace";

export type WorkflowLogEntry = { message: string; timestamp?: string };
export type WorkflowArtifact = { name: string; content: string };

export type WorkflowNode = {
  id: string;
  label: string;
  kind: "task" | "review" | "artifact";
  state: PipelineStageState;
  position: { x: number; y: number };
  dependencies?: readonly string[];
  blocked?: boolean;
  logs?: readonly WorkflowLogEntry[];
  artifacts?: readonly WorkflowArtifact[];
};
export type WorkflowEdge = {
  id: string;
  source: string;
  target: string;
  kind: "control" | "artifact";
  label?: string;
  sourceHandle?: "right";
  targetHandle?: "left";
};
export type WorkflowGraph = { nodes: WorkflowNode[]; edges: WorkflowEdge[] };

// Reserve space for the zoom controls. Explicit units work across both xyflow versions.
export const workflowFit = { padding: { left: "48px", right: "14px", y: "12px" }, maxZoom: 1 } as const;

// The proposed dependencies can change the layout without changing the task count.
// Ignore SSE updates that only affect status so manual pan and zoom survive.
export function workflowLayoutKey(nodes: readonly Pick<WorkflowNode, "position">[]) {
  return nodes.map(({ position: { x, y } }) => `${x},${y}`).join(";");
}

export function horizontalWorkflowPosition({ x, y }: WorkflowNode["position"]) {
  return { x: y * 1.8, y: x * 0.65 };
}

export function workflowEdgeHandles(edge: WorkflowEdge, horizontal: boolean) {
  return {
    sourceHandle: horizontal ? (edge.sourceHandle ? "bottom" : "right") : (edge.sourceHandle ?? "bottom"),
    targetHandle: horizontal ? (edge.targetHandle ? "top" : "left") : (edge.targetHandle ?? "top"),
  };
}

type WorkflowRun = NonNullable<Parameters<typeof pipelineStages>[0]> & {
  approval?: string | null;
  output?: string;
  workflow_draft?: string | null;
  workflow_nodes?: Record<string, string>;
  workflow_artifacts?: Record<string, string>;
  workflow_execution?: unknown;
  todos?: readonly WorkflowTodo[] | null;
  workflow_tasks?: readonly (WorkflowTodo & { task_id: string })[] | null;
  workflow_plan?: TaskPlan | null;
  workflow_results?: Record<string, unknown>;
  workflow_logs?: readonly (WorkflowLogEntry & { node_id: string })[];
};

export function chatWorkflow(run?: WorkflowRun): WorkflowGraph {
  const graph = todoWorkflow(run?.workflow_tasks ?? run?.todos ?? [], run?.workflow_plan);
  if (!run?.workflow_execution) return graph;
  for (const node of graph.nodes) {
    const reported = run.workflow_nodes?.[node.id];
    if (reported && Object.hasOwn(pipelineStageLabels, reported)) node.state = reported as PipelineStageState;
    node.logs = run.workflow_logs?.filter(log => log.node_id === node.id);
    if (Object.hasOwn(run.workflow_results ?? {}, node.id)) {
      node.artifacts = [{ name: "result.json", content: JSON.stringify(run.workflow_results?.[node.id], null, 2) }];
    }
  }
  return graph;
}

// The to-do artifact follows the shadcn Queue pattern: what is left first, then what is finished.
const finishedStates = new Set<PipelineStageState>(["done", "skipped", "rejected", "cancelled"]);
export function todoSections(graph: WorkflowGraph) {
  const finished = graph.nodes.filter(node => finishedStates.has(node.state));
  return {
    left: graph.nodes.filter(node => !finishedStates.has(node.state)),
    finished,
    // Skipped and cancelled branches are settled too, so a completed run reads as all done.
    done: finished.length,
  };
}

export type TodoDagEdge = {
  id: string;
  sourceIndex: number;
  targetIndex: number;
  lane: number;
  kind: WorkflowEdge["kind"];
  skipped: boolean;
};

export type TodoDagRail = {
  edges: TodoDagEdge[];
  laneCount: number;
  railWidth: number;
  externalDependencies: Map<string, string[]>;
};

export type TodoDagPath = {
  id: string;
  line: string;
  arrow: string;
  kind: WorkflowEdge["kind"];
  skipped: boolean;
};

const dagLaneGap = 10;
const dagArrowPad = 14;

export function todoDagRail(sectionNodes: readonly WorkflowNode[], graph: WorkflowGraph): TodoDagRail {
  const indexById = new Map(sectionNodes.map((node, index) => [node.id, index]));
  const labelById = new Map(graph.nodes.map(node => [node.id, node.label]));
  const skippedIds = new Set(sectionNodes.filter(node => node.state === "skipped").map(node => node.id));
  const externalDependencies = new Map<string, string[]>();
  const bySource = new Map<number, { edge: WorkflowEdge; targetIndex: number }[]>();

  for (const edge of graph.edges) {
    const sourceIndex = indexById.get(edge.source);
    const targetIndex = indexById.get(edge.target);
    if (targetIndex === undefined) continue;
    if (sourceIndex === undefined) {
      const label = labelById.get(edge.source);
      if (label) {
        const list = externalDependencies.get(edge.target) ?? [];
        if (!list.includes(label)) list.push(label);
        externalDependencies.set(edge.target, list);
      }
      continue;
    }
    if (sourceIndex === targetIndex) continue;
    const list = bySource.get(sourceIndex) ?? [];
    list.push({ edge, targetIndex });
    bySource.set(sourceIndex, list);
  }

  const groups = [...bySource.entries()].map(([sourceIndex, items]) => {
    const rows = [sourceIndex, ...items.map(item => item.targetIndex)];
    const minRow = Math.min(...rows);
    const maxRow = Math.max(...rows);
    return { sourceIndex, items, minRow, maxRow, span: maxRow - minRow };
  }).sort((a, b) => a.minRow - b.minRow || a.span - b.span);

  const lanes: [number, number][][] = [];
  const edges: TodoDagEdge[] = [];
  for (const group of groups) {
    let lane = lanes.findIndex(intervals => intervals.every(([start, end]) => end < group.minRow || start > group.maxRow));
    if (lane === -1) {
      lane = lanes.length;
      lanes.push([]);
    }
    lanes[lane].push([group.minRow, group.maxRow]);
    for (const { edge, targetIndex } of group.items) {
      edges.push({
        id: edge.id,
        sourceIndex: group.sourceIndex,
        targetIndex,
        lane,
        kind: edge.kind,
        skipped: skippedIds.has(edge.target),
      });
    }
  }

  const laneCount = lanes.length;
  return {
    edges,
    laneCount,
    railWidth: laneCount ? laneCount * dagLaneGap + dagArrowPad : 0,
    externalDependencies,
  };
}

export function todoDagPaths(rail: TodoDagRail, rowCenters: readonly number[]): TodoDagPath[] {
  if (!rail.laneCount || !rail.edges.length) return [];
  const hasIn = new Set(rail.edges.map(edge => edge.targetIndex));
  const hasOut = new Set(rail.edges.map(edge => edge.sourceIndex));
  const srcX = rail.railWidth - 3;
  const tgtX = rail.railWidth - 4;
  const paths: TodoDagPath[] = [];

  for (const edge of rail.edges) {
    const rawSy = rowCenters[edge.sourceIndex];
    const rawTy = rowCenters[edge.targetIndex];
    if (rawSy === undefined || rawTy === undefined) continue;
    const sy = hasIn.has(edge.sourceIndex) && hasOut.has(edge.sourceIndex) ? rawSy + 2.5 : rawSy;
    const ty = hasIn.has(edge.targetIndex) && hasOut.has(edge.targetIndex) ? rawTy - 2.5 : rawTy;
    const lx = rail.railWidth - dagArrowPad - edge.lane * dagLaneGap;
    const dir = ty >= sy ? 1 : -1;
    const r = Math.min(4.5, Math.abs(ty - sy) / 2, Math.max(0, (srcX - lx) / 2));
    const line = `M ${srcX} ${sy} H ${lx + r} Q ${lx} ${sy} ${lx} ${sy + dir * r} V ${ty - dir * r} Q ${lx} ${ty} ${lx + r} ${ty} H ${tgtX - 1}`;
    const arrow = `M ${tgtX - 4.5} ${ty - 3} L ${tgtX} ${ty} L ${tgtX - 4.5} ${ty + 3}`;
    paths.push({ id: edge.id, line, arrow, kind: edge.kind, skipped: edge.skipped });
  }
  return paths;
}

export function liveWorkflow(run?: WorkflowRun): WorkflowGraph {
  if (run?.workflow_execution) return chatWorkflow(run);
  if (run && Object.keys(run.workflow_nodes ?? {}).length) return parallelWorkflow(run);
  const draft = run?.workflow_draft ?? run?.approval;
  const nodes: WorkflowNode[] = pipelineStages(run).map(({ id, label, state }, index) => ({
    id, label, state, kind: id === "review" ? "review" : "task",
    position: { x: 0, y: index * 106 },
    logs: run?.workflow_logs?.filter(entry => entry.node_id === id),
    artifacts: id === "result"
      ? run?.status === "completed" && run.output !== undefined ? [{ name: "result.txt", content: run.output }] : []
      : draft != null ? [{ name: "draft.txt", content: draft }] : [],
  }));
  return {
    nodes,
    edges: [
      { id: "draft-review", source: "draft", target: "review", kind: "control" },
      { id: "review-result", source: "review", target: "result", kind: "control" },
    ],
  };
}

type DemoNode = Omit<WorkflowNode, "state">;
const demoNodes: DemoNode[] = [
  { id: "prepare", label: "Prepare input", kind: "task", position: { x: 200, y: 0 } },
  { id: "extract", label: "Extract findings", kind: "task", position: { x: 25, y: 115 } },
  { id: "validate", label: "Run checks", kind: "task", position: { x: 375, y: 115 } },
  { id: "draft", label: "draft.json", kind: "artifact", position: { x: 0, y: 237 } },
  { id: "review", label: "Human review", kind: "review", position: { x: 200, y: 275 } },
  { id: "publish", label: "Publish result", kind: "task", position: { x: 60, y: 410 } },
  { id: "stop", label: "Close workflow", kind: "task", position: { x: 345, y: 410 } },
];
const demoEdges: WorkflowEdge[] = [
  { id: "prepare-extract", source: "prepare", target: "extract", kind: "control" },
  { id: "prepare-validate", source: "prepare", target: "validate", kind: "control" },
  { id: "extract-review", source: "extract", target: "review", kind: "control" },
  { id: "validate-review", source: "validate", target: "review", kind: "control" },
  { id: "extract-draft", source: "extract", target: "draft", kind: "artifact" },
  { id: "draft-review", source: "draft", target: "review", kind: "artifact", sourceHandle: "right", targetHandle: "left" },
  { id: "review-publish", source: "review", target: "publish", kind: "control", label: "Approved" },
  { id: "review-stop", source: "review", target: "stop", kind: "control", label: "Rejected" },
];

function parallelWorkflow(run: WorkflowRun): WorkflowGraph {
  const runtimeId: Record<string, string> = { prepare: "draft", draft: "artifact" };
  const stages = pipelineStages(run);
  const draft = run.workflow_artifacts?.["draft.txt"] ?? run.workflow_draft;
  const terminal = ["completed", "rejected"].includes(run.status);
  const nodes = demoNodes.map<WorkflowNode>(node => {
    const id = runtimeId[node.id] ?? node.id;
    const reported = run.workflow_nodes?.[id];
    let state: PipelineStageState = reported && reported in pipelineStageLabels ? reported as PipelineStageState : "pending";
    if (id === "artifact" && draft != null) state = "done";
    if (id === "review") state = stages[1].state;
    if (terminal && state === "pending" && (id === "publish" || id === "stop")) state = "skipped";
    return {
      ...node, id, state,
      label: id === "draft" ? "Prepare draft" : id === "artifact" ? "draft.txt" : node.label,
      logs: run.workflow_logs?.filter(log => log.node_id === id || (id === "publish" && log.node_id === "result")),
      artifacts: id === "publish" && run.status === "completed"
        ? [{ name: "result.txt", content: run.output ?? "" }]
        : ["artifact", "draft", "extract", "validate", "review"].includes(id) && draft != null
          ? [{ name: "draft.txt", content: draft }] : [],
    };
  });
  const edges = demoEdges.map(edge => ({
    ...edge,
    source: edge.id === "extract-draft" ? "draft" : runtimeId[edge.source] ?? edge.source,
    target: runtimeId[edge.target] ?? edge.target,
  }));
  return { nodes, edges };
}

export const plannedWorkflowScenarioId = "pipeline.dag.execute-plan";

export const workflowScenarios = [
  { id: "pipeline.dag.parallel", title: "Parallel execution", summary: "Extraction and validation run at the same time." },
  { id: "pipeline.dag.approval", title: "Artifact and approval", summary: "The draft artifact reaches the review gate after both tasks finish." },
  { id: "pipeline.dag.node-inspection", title: "Inspect node details", summary: "Select Human review to inspect its status, execution log, and draft artifact." },
  { id: "pipeline.dag.approved", title: "Approved branch", summary: "Approval publishes the result and skips the rejection branch." },
  { id: "pipeline.dag.rejected", title: "Rejected branch", summary: "Rejection closes the workflow and skips publishing." },
  { id: plannedWorkflowScenarioId, title: "Execute a workflow plan", summary: "Count words and format the normalized text in parallel, then combine their outputs." },
] as const;

export type WorkflowScenarioId = typeof workflowScenarios[number]["id"];

export const workflowSources = {
  next: "apps/ui/next/components/agent/workflow-dag.tsx",
  nextDetails: "apps/ui/next/components/agent/workflow-node-details.tsx",
  nextSheet: "apps/ui/next/components/ui/sheet.tsx",
  vue: "apps/ui/vue/src/components/agent/WorkflowDag.vue",
  vueNode: "apps/ui/vue/src/components/agent/WorkflowDagNode.vue",
  vueDetails: "apps/ui/vue/src/components/agent/WorkflowNodeDetails.vue",
  vueSheet: "apps/ui/vue/src/components/ui/sheet/SheetContent.vue",
  scenarios: "packages/design-tokens/workflow.ts",
  replay: "packages/design-tokens/workflow-replay.ts",
  executor: "core/src/agent_workbench_core/workflow_execution.py",
  runLogs: "apps/api/fastapi/run_state.py",
  states: "packages/design-tokens/workspace.ts",
  styles: "packages/design-tokens/theme.css",
} as const;

export function workflowScenarioId(value: string | null): WorkflowScenarioId {
  return workflowScenarios.find(({ id }) => id === value)?.id ?? workflowScenarios[0].id;
}

// Keep bare numbered links compatible with the original Workflow gallery.
export function galleryRoute(url: URL) {
  const tab = url.searchParams.get("tab");
  const id = url.searchParams.get("scenario");
  const index = /^#[1-9]\d*$/.test(url.hash) ? Number(url.hash.slice(1)) - 1 : undefined;
  if (tab === "a2ui" || tab === "tests") return { tab, step: index };
  const workflow = tab !== "chat" && (tab === "workflow" || id || url.hash === "#workflow-dag"
    || index !== undefined || url.searchParams.get("view") === "workflow-gallery");
  return workflow
    ? { tab: "pipeline", id: workflowScenarios[index ?? -1]?.id ?? (id ? workflowScenarioId(id) : undefined) }
    : { tab: "chat", step: index };
}

export function pushGalleryRoute(tab: string, index?: number) {
  const url = new URL(location.href);
  if (url.searchParams.get("view") === "workflow-gallery") url.searchParams.set("view", "gallery");
  url.searchParams.delete("scenario");
  if (tab === "pipeline") url.searchParams.set("tab", "workflow");
  else if (tab === "a2ui" || tab === "tests") url.searchParams.set("tab", tab);
  else if (index !== undefined) url.searchParams.set("tab", "chat");
  else url.searchParams.delete("tab");
  url.hash = index === undefined ? "" : String(index + 1);
  if (url.href !== location.href) history.pushState(null, "", url);
  return galleryRoute(url);
}

const waitingForApproval = {
  prepare: "done", extract: "done", validate: "done", draft: "done", review: "waiting",
} as const;

const demoStates: Record<WorkflowScenarioId, Partial<Record<string, PipelineStageState>>> = {
  "pipeline.dag.parallel": { prepare: "done", extract: "running", validate: "running" },
  "pipeline.dag.approval": waitingForApproval,
  "pipeline.dag.approved": { prepare: "done", extract: "done", validate: "done", draft: "done", review: "done", publish: "done", stop: "skipped" },
  "pipeline.dag.rejected": { prepare: "done", extract: "done", validate: "done", draft: "done", review: "rejected", publish: "skipped", stop: "done" },
  "pipeline.dag.node-inspection": waitingForApproval,
  [plannedWorkflowScenarioId]: {},
};

const demoMessages: Partial<Record<PipelineStageState, string>> = {
  running: "Task started.",
  waiting: "Waiting for a human decision.",
  done: "Step finished.",
  rejected: "Draft rejected.",
  skipped: "Skipped after branch selection.",
};

const demoDraft = {
  name: "draft.json",
  content: JSON.stringify({ findings: ["Input normalized", "Required fields present"] }, null, 2),
};

export function previewWorkflow(id: WorkflowScenarioId): WorkflowGraph {
  const states = demoStates[id];
  return {
    nodes: demoNodes.map(node => {
      const state = states[node.id] ?? "pending";
      const message = demoMessages[state];
      return {
        ...node, state, logs: message ? [{ message }] : [],
        artifacts: states.draft === "done" && ["extract", "draft", "review"].includes(node.id) ? [demoDraft] : [],
      };
    }),
    edges: demoEdges,
  };
}

export type WorkflowTodo = { content: string; status: "pending" | "in_progress" | "completed" | "failed" };

export const documentationPlan: WorkflowTodo[] = [
  { content: "Review the current docs", status: "completed" },
  { content: "Draft updates", status: "in_progress" },
  { content: "Check the changes", status: "pending" },
];

export type TaskPlan = {
  plan_revision: number;
  dependencies?: readonly { from_task_id: string; to_task_id: string }[];
};

export function todoWorkflow(
  todos: readonly (WorkflowTodo & { task_id?: string })[], plan?: TaskPlan | null,
): WorkflowGraph {
  const states = { pending: "pending", in_progress: "running", completed: "done", failed: "failed" } as const;
  const nodes = todos.map<WorkflowNode>((todo, index) => ({
    id: todo.task_id ?? `todo-${index + 1}`,
    label: todo.content,
    kind: "task",
    state: states[todo.status],
    position: { x: 0, y: index * 112 },
  }));
  const byId = new Map(nodes.map(node => [node.id, node]));
  const depths = new Map(nodes.map(node => [node.id, 0]));
  const edges = (plan?.dependencies ?? []).filter(edge => depths.has(edge.from_task_id) && depths.has(edge.to_task_id))
    .map<WorkflowEdge>(({ from_task_id, to_task_id }) => ({
      id: `${from_task_id}-${to_task_id}`, source: from_task_id, target: to_task_id, kind: "control",
    }));
  if (!edges.length) return { nodes, edges };
  const predecessors = new Map<string, WorkflowNode[]>();
  for (const { source, target } of edges) {
    const list = predecessors.get(target) ?? [];
    list.push(byId.get(source)!);
    predecessors.set(target, list);
  }
  for (const [target, preds] of predecessors) {
    const node = byId.get(target)!;
    node.dependencies = preds.map(pred => pred.label);
    node.blocked = node.state === "pending" && preds.some(pred => pred.state !== "done");
  }
  for (let step = 0; step < nodes.length; step++) {
    let changed = false;
    for (const { source, target } of edges) {
      const depth = depths.get(source)! + 1;
      if (depth <= depths.get(target)!) continue;
      depths.set(target, depth);
      changed = true;
    }
    if (!changed) break;
  }
  const layers = new Map<number, WorkflowNode[]>();
  for (const node of nodes) {
    const depth = depths.get(node.id)!;
    if (!layers.has(depth)) layers.set(depth, []);
    layers.get(depth)!.push(node);
  }
  for (const [depth, layer] of layers) {
    layer.forEach((node, index) => { node.position = { x: (index - (layer.length - 1) / 2) * 210, y: depth * 112 }; });
  }
  return { nodes, edges };
}
