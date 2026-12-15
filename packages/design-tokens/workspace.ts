export const workspaceModes = {
  chat: {
    label: "Deep Agents",
    runtime: "Deep Agents",
    description: "Explore an idea, ask a question, or work through a task in conversation.",
    prompt: "Message Deep Agents…",
    sampleLabel: "Count words",
    sample: "Count words in one two three",
  },
  pipeline: {
    label: "Workflow",
    runtime: "LangGraph",
    description: "Start a workflow, review the draft, and decide whether it should finish.",
    prompt: "Enter text for the workflow…",
    sampleLabel: "Try text cleanup",
    sample: "Clean    up   this     text",
  },
} as const;

export const runLabels = {
  running: "In progress",
  waiting: "Awaiting approval",
  completed: "Completed",
  rejected: "Rejected",
  cancelled: "Cancelled",
  failed: "Failed",
} as const;

export const pipelineStagesDefinition = [
  { id: "draft", label: "Prepare draft" },
  { id: "review", label: "Human review" },
  { id: "result", label: "Return result" },
] as const;

export const pipelineStageLabels = {
  pending: "Pending",
  running: "In progress",
  waiting: "Awaiting decision",
  done: "Done",
  rejected: "Rejected",
  cancelled: "Cancelled",
  failed: "Failed",
  skipped: "Skipped",
} as const;

export type PipelineStageState = keyof typeof pipelineStageLabels;

export function pipelineStages(run?: { status: keyof typeof runLabels; step?: string | null }) {
  let states: [PipelineStageState, PipelineStageState, PipelineStageState] = ["pending", "pending", "pending"];

  if (run) {
    switch (run.status) {
      case "running":
        states = run.step === "review" ? ["done", "done", "running"] : ["running", "pending", "pending"];
        break;
      case "waiting":
        states = ["done", "waiting", "pending"];
        break;
      case "completed":
        states = ["done", "done", "done"];
        break;
      case "rejected":
        states = ["done", "rejected", "skipped"];
        break;
      case "cancelled":
      case "failed":
        states = run.step === "review" ? ["done", run.status, "skipped"] : [run.status, "skipped", "skipped"];
        break;
    }
  }

  return pipelineStagesDefinition.map((stage, index) => ({
    ...stage,
    state: states[index],
    statusLabel: pipelineStageLabels[states[index]],
  }));
}

export const chatSuggestions = [
  { label: "AI review", prompt: "Plan and run an AI review: Please check the release notes before launch." },
  { label: "Plan a workflow", prompt: "Plan and run a text review: Verify these words" },
  { label: "Make a to-do list", prompt: "Plan a documentation update" },
  { label: workspaceModes.chat.sampleLabel, prompt: workspaceModes.chat.sample },
];

// Sidebar views. Each view renders inside the workbench so the sidebar stays in place.
export const workbenchViews = ["chat", "pipeline", "observe", "gallery"] as const;
export type WorkbenchView = typeof workbenchViews[number];

export function workbenchView(url: URL): WorkbenchView | undefined {
  const view = url.searchParams.get("view");
  if (/^\/gallery\/?$/.test(url.pathname) || view === "gallery" || view === "workflow-gallery") return "gallery";
  return undefined;
}

// Only the Gallery has its own address so its scenario links keep working.
// Desktop builds serve one document, so they use ?view=gallery instead of /gallery.
export function pushWorkbenchView(view: WorkbenchView, useQuery = false) {
  const url = new URL(location.href);
  const gallery = workbenchView(url) === "gallery";
  if (view === "gallery" ? gallery : !gallery) return;
  if (view === "gallery") {
    if (useQuery) url.searchParams.set("view", "gallery");
    else url.pathname = "/gallery";
  } else {
    for (const key of ["view", "tab", "scenario"]) url.searchParams.delete(key);
    url.hash = "";
    if (url.pathname.startsWith("/gallery")) url.pathname = "/";
  }
  history.pushState(null, "", url);
}
