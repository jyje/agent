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

// Workbench views. Each view renders inside the main column so the sidebar stays in place.
export const workbenchViews = ["home", "sessions", "observe", "gallery", "settings"] as const;
export type WorkbenchView = typeof workbenchViews[number];

export type WorkbenchRoute = {
  view: WorkbenchView;
  sessionId?: string;
  traceId?: string;
};

export function workbenchRoute(url: URL): WorkbenchRoute {
  const path = url.pathname.replace(/\/+$/, "") || "/";
  const viewParam = url.searchParams.get("view");
  const traceId = url.searchParams.get("trace") || undefined;
  const sessionParam = url.searchParams.get("session") || undefined;

  if (path === "/gallery" || viewParam === "gallery" || viewParam === "workflow-gallery") {
    return { view: "gallery" };
  }
  if (path === "/observability" || viewParam === "observability" || viewParam === "observe") {
    return { view: "observe", traceId };
  }
  if (path === "/settings" || viewParam === "settings") {
    return { view: "settings" };
  }
  if (path === "/sessions" || viewParam === "sessions") {
    return { view: "sessions", sessionId: sessionParam };
  }
  const sessionMatch = path.match(/^\/sessions\/([^/]+)$/);
  if (sessionMatch) {
    return { view: "sessions", sessionId: decodeURIComponent(sessionMatch[1]) };
  }
  return { view: "home" };
}

export function workbenchView(url: URL): WorkbenchView {
  return workbenchRoute(url).view;
}

export function pushWorkbenchView(
  view: WorkbenchView,
  useQuery = false,
  options?: { sessionId?: string; traceId?: string; replace?: boolean },
) {
  const url = new URL(location.href);
  const preserveGallery = view === "gallery" && workbenchRoute(url).view === "gallery";
  if (!preserveGallery) {
    for (const key of ["view", "tab", "scenario", "session", "trace"]) {
      url.searchParams.delete(key);
    }
    url.hash = "";
  }
  if (useQuery) {
    url.pathname = "/";
    if (view !== "home") url.searchParams.set("view", view === "observe" ? "observability" : view);
    if (view === "sessions" && options?.sessionId) url.searchParams.set("session", options.sessionId);
    if (view === "observe" && options?.traceId) url.searchParams.set("trace", options.traceId);
  } else {
    if (view === "home") url.pathname = "/";
    else if (view === "gallery") url.pathname = "/gallery";
    else if (view === "observe") {
      url.pathname = "/observability";
      if (options?.traceId) url.searchParams.set("trace", options.traceId);
    } else if (view === "settings") url.pathname = "/settings";
    else if (view === "sessions") {
      url.pathname = options?.sessionId
        ? `/sessions/${encodeURIComponent(options.sessionId)}`
        : "/sessions";
    }
  }
  if (url.href === location.href) return;
  if (options?.replace) history.replaceState(null, "", url);
  else history.pushState(null, "", url);
}

// Keep the rail's focus order consistent across React and Vue webviews.
export function watchRail(setOpen: (open: boolean) => void) {
  const mobile = matchMedia("(max-width: 760px)");
  const sync = () => {
    if (mobile.matches && document.getElementById("navigation")?.contains(document.activeElement)) {
      focusRail(false);
    }
    setOpen(!mobile.matches);
  };
  sync();
  mobile.addEventListener("change", sync);
  return () => mobile.removeEventListener("change", sync);
}

export function focusRail(open: boolean) {
  requestAnimationFrame(() => {
    document.querySelector<HTMLElement>(open ? "#navigation .workbench-brand-link" : '[aria-controls="navigation"]')?.focus();
  });
}
