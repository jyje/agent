import { EventSource } from "eventsource";
import type { components } from "./schema.js";

export type RunMetrics = components["schemas"]["RunMetrics"];

type Snapshot = components["schemas"]["Snapshot"];
type OptionalDetails = "trace_id" | "provider" | "model_label" | "model_activity" | "workflow_brief" | "workflow_execution" | "workflow_results" | "workflow_tasks" | "workflow_plan" | "todos" | "tool_results" | "workflow_logs" | "workflow_draft" | "workflow_nodes" | "workflow_artifacts" | "effort" | "metrics" | "checkpoint_id" | "reasoning" | "reasoning_active" | "reasoning_duration_ms";
export type Run = Required<Omit<Snapshot, OptionalDetails>> & Pick<Snapshot, OptionalDetails>;
export type Kind = Run["kind"];
export type WorkflowExecution = components["schemas"]["WorkflowExecution"];
export type WorkflowPlanUpdate = components["schemas"]["WorkflowPlanUpdate"];
export type WorkflowTask = components["schemas"]["WorkflowTask"];
export type Status = Run["status"];

export function latestTaskRun(items: readonly Run[]) {
  let latest: Run | undefined;
  for (let index = items.length - 1; index >= 0; index--) {
    const run = items[index];
    if (!latest && (run.workflow_tasks != null || run.todos != null)) {
      latest = run;
      if (run.workflow_execution || !run.workflow_tasks?.length) return run;
    }
    const tasks = latest?.workflow_tasks;
    if (latest && tasks && run.thread_id === latest.thread_id &&
        run.workflow_execution && run.status === "completed" &&
        run.workflow_plan?.plan_revision === latest.workflow_plan?.plan_revision &&
        run.workflow_tasks?.length === tasks.length &&
        run.workflow_tasks.every((task, offset) =>
          task.task_id === tasks[offset].task_id && task.content === tasks[offset].content &&
          task.status === tasks[offset].status)) {
      return run;
    }
  }
  return latest;
}

export function workflowApprovalText(run: Run) {
  const execution = run.workflow_execution;
  if (!execution) return run.approval ?? "";
  const steps = execution.tasks.map(task => {
    const step = execution.steps[task.task_id];
    const inputs = step.inputs && Object.keys(step.inputs).length ? ` ${JSON.stringify(step.inputs)}` : "";
    return `• ${task.content} (${step.handler})${inputs}`;
  });
  return [run.approval, ...steps].join("\n");
}

// Tasks a workflow ran after approval, shown like tool calls with their actual results.
export function executedTasks(run: Run): { tools: string[]; results: string[] } {
  const execution = run.workflow_execution;
  const outputs = run.workflow_results ?? {};
  if (!execution) return { tools: [], results: [] };
  const names = new Map(execution.tasks.map(task => [task.task_id, execution.steps[task.task_id]?.handler || task.content]));
  const format = (value: unknown) => {
    if (typeof value === "string") return value;
    if (value && typeof value === "object" && !Array.isArray(value)) {
      // Collected results are keyed by task ID. Show the handler names instead.
      value = Object.fromEntries(Object.entries(value).map(([key, item]) => [names.get(key) ?? key, item]));
    }
    return JSON.stringify(value, null, 2);
  };
  const done = execution.tasks.filter(task => Object.hasOwn(outputs, task.task_id));
  return { tools: done.map(task => names.get(task.task_id)!), results: done.map(task => format(outputs[task.task_id])) };
}

export const isTerminal = (status: Status) => status !== "running" && status !== "waiting";

// Prompt input submit states, named after the AI Elements ChatStatus values.
export type SubmitStatus = "ready" | "submitted" | "streaming";
export function submitStatus(busy: boolean, active: boolean): SubmitStatus {
  return busy ? "submitted" : active ? "streaming" : "ready";
}

// Text attachments are read in the browser and sent inside the prompt, within the API's 8000-character limit.
export const promptLimit = 8000;
export const attachmentAccept = "text/*,.md,.markdown,.json,.jsonl,.csv,.tsv,.yaml,.yml,.toml,.ini,.xml,.html,.css,.js,.jsx,.ts,.tsx,.vue,.py,.rb,.go,.rs,.java,.kt,.swift,.c,.h,.cpp,.sql,.sh,.log";
export type PromptAttachment = { id: string; name: string; text: string };
export function attachmentPrompt(text: string, files: readonly PromptAttachment[]) {
  const blocks = files.map(file => `<attachment name="${file.name.replace(/"/g, "'")}">\n${file.text}\n</attachment>`);
  // Without a message the file names lead, so session titles stay readable.
  const lead = text.trim() || files.map(file => file.name).join(", ");
  return [lead, ...blocks].filter(Boolean).join("\n\n");
}
// Split a sent prompt back into its message and attachment names for the conversation bubble.
export function promptParts(prompt: string) {
  const files: string[] = [];
  const text = prompt.replace(/\n*<attachment name="([^"]*)">\n[\s\S]*?\n<\/attachment>/g, (_, name: string) => {
    files.push(name);
    return "";
  }).trim();
  return { text, files };
}
export async function readAttachments(files: Iterable<File>, current: readonly PromptAttachment[] = []) {
  const added: PromptAttachment[] = [];
  const rejected: string[] = [];
  for (const file of files) {
    const text = file.size <= promptLimit * 4 ? await file.text().catch(() => "") : "";
    // NUL bytes mean a binary file. The model only receives text.
    if (!text || text.includes("\u0000")) rejected.push(file.name);
    else added.push({ id: `${file.name}-${file.size}-${file.lastModified}-${current.length + added.length}`, name: file.name, text });
  }
  return { files: [...current, ...added], rejected };
}


export type ModelChoice = "fake" | "none" | "server" | "openai" | "anthropic" | "gemini" | "nim" | "copilot" | "codex"
  | "openrouter" | "litellm" | "openai-compatible" | "anthropic-compatible" | `prov_${string}`;
// This is a browser preference, never authority to read the server's saved logins.
export function privateHttpOrigin() {
  if (typeof location === "undefined" || location.protocol !== "http:") return "";
  const ipv4 = /^(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d+\.\d+$/;
  return ipv4.test(location.hostname) ? location.origin : "";
}

export function canEnterKey(trustPrivateHttp = false) {
  return window.isSecureContext || location.protocol === "tauri:" || (trustPrivateHttp && !!privateHttpOrigin());
}

export function workflowProgress(run: Run, labels?: { waiting: string; reviewing: string; summarizing: string }) {
  const states = Object.values(run.workflow_nodes ?? {});
  const done = states.filter(state => state === "done").length;
  const count = run.workflow_execution ? `${done} / ${states.length}` : "";
  const activity = run.model_activity === "Reviewing text" ? labels?.reviewing || run.model_activity
    : run.model_activity === "Writing progress update" ? labels?.summarizing || run.model_activity
    : run.model_activity || (run.status === "waiting" ? labels?.waiting || "Awaiting approval" : "");
  return [run.model_label, count, activity].filter(Boolean).join(" · ");
}

// Browsers report an unreachable server only as "TypeError: Failed to fetch".
export async function fetchApi(url: string, init: RequestInit) {
  try {
    return await fetch(url, init);
  } catch {
    throw new Error("Could not reach the API. Check that it is running, then retry.");
  }
}

export const errorMessage = (error: unknown) => error instanceof Error ? error.message : String(error);

export function createClient(baseUrl: string, token?: string, initial: ModelChoice = "server", workspace?: "tests") {
  let choice = initial;
  let key = "";
  let model = "";
  let effort = "";
  const base = baseUrl.replace(/\/$/, "");
  const common: Record<string, string> = {
    ...(token && { Authorization: `Bearer ${token}` }),
    ...(workspace && { "X-Agent-Workspace": workspace }),
  };
  async function request(path: string, body?: object): Promise<Run> {
    const modelHeaders: Record<string, string> = {};
    if (choice !== "server" && (path === "/runs" || path.endsWith("/resume"))) {
      modelHeaders["X-Agent-Provider"] = choice;
      if (key) modelHeaders["X-Agent-Key"] = key;
      if (model) modelHeaders["X-Agent-Model"] = model;
      if (effort) modelHeaders["X-Agent-Effort"] = effort;
    }
    const response = await fetchApi(base + path, body === undefined ? { headers: common } : {
      method: "POST",
      redirect: "error",
      headers: { "Content-Type": "application/json", ...common, ...modelHeaders },
      body: JSON.stringify(body),
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === "string" ? error.detail : `HTTP ${response.status}`);
    }
    return response.json();
  }

  return {
    configure(next: ModelChoice, secret: string, name = "") {
      choice = next;
      key = secret.trim();
      model = name;
      effort = "";
    },
    // Reasoning effort applies to the next request, so it can change within a session.
    setEffort(level: string) {
      effort = level;
    },
    create: (kind: Kind, prompt: string, thread_id?: string, request_id?: string, plan?: { workflow_plan_update?: WorkflowPlanUpdate; workflow_tasks?: WorkflowTask[]; workflow_execution?: WorkflowExecution; surfaces?: boolean }) =>
      request("/runs", { kind, prompt, thread_id, request_id, ...plan }),
    read: (id: string) => request(`/runs/${id}`),
    resume: (id: string, approved: boolean) => request(`/runs/${id}/resume`, { approved }),
    cancel: (id: string) => request(`/runs/${id}/cancel`, {}),
    subscribe(id: string, update: (run: Run) => void, onConnection: (connected: boolean) => void, afterRevision?: number) {
      const source = new EventSource(`${base}/runs/${id}/events`, {
        fetch: (input, init) => {
          const headers = new Headers(init?.headers);
          for (const [name, value] of Object.entries(common)) headers.set(name, value);
          if (afterRevision !== undefined && !headers.has("Last-Event-ID")) {
            headers.set("Last-Event-ID", String(afterRevision));
          }
          return fetch(input, { ...init, headers });
        },
      });
      source.onopen = () => onConnection(true);
      source.onerror = () => onConnection(false);
      source.onmessage = ({ data }) => {
        const run: Run = JSON.parse(data);
        update(run);
        if (isTerminal(run.status)) source.close();
      };
      return () => source.close();
    },
  };
}

export interface WorkbenchState {
  run?: Run;
  history: Run[];
  busy: boolean;
  connected: boolean;
  error: string;
}

export function createWorkbench(baseUrl: string, update: (state: WorkbenchState) => void, token?: string, initial: ModelChoice = "server") {
  const client = createClient(baseUrl, token, initial);
  let state: WorkbenchState = { history: [], busy: false, connected: true, error: "" };
  let unsubscribe: (() => void) | undefined;
  let frame: ReturnType<typeof setTimeout> | undefined;
  const pending: Run[] = [];

  function publish(changes: Partial<WorkbenchState>) {
    state = { ...state, ...changes };
    update(state);
  }

  function accept(run: Run) {
    if (state.run?.id === run.id && state.run.revision >= run.revision) return;
    publish({ run });
  }

  function presentFrame() {
    const next = pending.shift();
    if (!next) {
      frame = undefined;
      return;
    }
    accept(next);
    frame = setTimeout(presentFrame, 100);
  }

  function streamUpdate(run: Run) {
    // Make bursts of real SSE transitions visible without delaying a lone update.
    if (run.workflow_execution && run.status !== "waiting" && !run.model_activity && !run.workflow_brief &&
        typeof window !== "undefined") {
      pending.push(run);
      if (frame === undefined) presentFrame();
    } else {
      accept(run);
    }
  }

  function unwatch() {
    unsubscribe?.();
    unsubscribe = undefined;
    clearTimeout(frame);
    frame = undefined;
    pending.length = 0;
  }

  function watch(run: Run) {
    unwatch();
    publish({ run, connected: true });
    if (!isTerminal(run.status)) {
      unsubscribe = client.subscribe(run.id, streamUpdate, connected => publish({ connected }), run.revision);
    }
  }

  async function perform(action: () => Promise<void>) {
    if (state.busy) return;
    publish({ busy: true, error: "" });
    try {
      await action();
      return true;
    } catch (error) {
      publish({ error: errorMessage(error) });
    } finally {
      publish({ busy: false });
    }
  }

  return {
    configure: client.configure,
    setEffort: client.setEffort,
    start: (kind: Kind, prompt: string) => perform(async () => {
      const previous = state.run;
      const continuation = kind === "chat" && previous?.kind === "chat" &&
        (previous.status === "completed" || (previous.workflow_execution && isTerminal(previous.status)))
        ? previous : undefined;
      const run = await client.create(kind, prompt, continuation?.thread_id);
      publish({ history: continuation ? [...state.history, continuation] : [] });
      watch(run);
    }),
    load: (id: string, prior: string[] = []) => perform(async () => {
      const run = await client.read(id);
      const history = await Promise.all(prior.map(other => client.read(other)));
      publish({ history: history.filter(item => item.thread_id === run.thread_id) });
      watch(run);
    }),
    decide: (approved: boolean) => perform(async () => {
      if (state.run) accept(await client.resume(state.run.id, approved));
    }),
    cancel: () => perform(async () => {
      if (state.run) accept(await client.cancel(state.run.id));
    }),
    reset() {
      if (state.busy) return;
      unwatch();
      publish({ run: undefined, history: [], connected: true, error: "" });
    },
    close() {
      unwatch();
      client.configure("fake", "");
    },
  };
}
