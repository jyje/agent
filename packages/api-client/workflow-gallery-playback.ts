import { createClient, isTerminal, type Run, type WorkflowExecution } from "./index";
import { newGalleryRunId } from "./gallery-playback";
import { galleryArchive, recordingStorage, type GalleryRecording } from "./gallery-recordings";

const [normalize, countWords, uppercase, collect] = [1, 2, 3, 4].map(
  n => `00000000-0000-4000-8000-00000000000${n}`,
);
export const plannedWorkflowExample: WorkflowExecution = {
  tasks: [
    { task_id: normalize, content: "Normalize text", status: "pending" },
    { task_id: countWords, content: "Count words", status: "pending" },
    { task_id: uppercase, content: "Format uppercase", status: "pending" },
    { task_id: collect, content: "Collect results", status: "pending" },
  ],
  plan: {
    plan_revision: 1, task_ids: [normalize, countWords, uppercase, collect],
    dependencies: [[normalize, countWords], [normalize, uppercase], [countWords, collect], [uppercase, collect]]
      .map(([from_task_id, to_task_id]) => ({ from_task_id, to_task_id })),
  },
  steps: {
    [normalize]: { handler: "normalize_text", inputs: { text: "  Review the   local deployment checklist. " } },
    [countWords]: { handler: "count_words" },
    [uppercase]: { handler: "uppercase" },
    [collect]: { handler: "collect" },
  },
};

export const plannedWorkflowPreview = {
  status: "running", workflow_execution: plannedWorkflowExample,
  workflow_plan: plannedWorkflowExample.plan, workflow_tasks: plannedWorkflowExample.tasks,
} as const;

// Three runs tell one story: the first is approved, the second is rejected, and the last runs a prepared plan.
// Approving and rejecting exclude each other, so they need separate runs.
const prompts = [
  "Review the   local deployment checklist.",
  "Review the   LAN access checklist.",
  "Count and format the local deployment checklist.",
];
export function reviewDecision(run: Run) {
  if (run.workflow_execution) return;
  return run.status === "rejected" ? "The reviewer rejected the draft."
    : run.workflow_nodes?.publish === "done" ? "The reviewer approved the draft." : undefined;
}

type Step = { branch: number; part: "before-review" | "review" | "after-review" | "whole"; approve?: boolean };
const steps: Record<string, Step> = {
  "pipeline.dag.parallel": { branch: 0, part: "before-review" },
  "pipeline.dag.approval": { branch: 0, part: "review" },
  "pipeline.dag.node-inspection": { branch: 0, part: "review" },
  "pipeline.dag.approved": { branch: 0, part: "after-review", approve: true },
  "pipeline.dag.rejected": { branch: 1, part: "whole", approve: false },
  "pipeline.dag.execute-plan": { branch: 2, part: "whole" },
};
// Recordings used to store a position in this order.
const formerOrder = ["parallel", "approval", "approved", "rejected", "node-inspection", "execute-plan"].map(name => `pipeline.dag.${name}`);

type Branch = { id: string; frames: Run[]; accepted: boolean };
type SavedWorkflow = { scenario?: string; step?: number; cursor: number; branches: Branch[] };
const savedScenario = (saved?: SavedWorkflow | null) => saved?.scenario ?? formerOrder[saved?.step ?? -1];
const key = "workbench.gallery.live-workflow.v2";
function restore() {
  try {
    const current = recordingStorage().getItem(key);
    if (current) return JSON.parse(current) as SavedWorkflow;
    const legacy = JSON.parse(recordingStorage().getItem("workbench.gallery.live-workflow.v1") ?? "null");
    if (!legacy) return null;
    return { scenario: legacy.scenario, cursor: Number(legacy.cursor), branches: legacy.branches as Branch[] };
  } catch {
    return null;
  }
}
export type WorkflowGalleryState = {
  index: number;
  playing: boolean;
  frames: readonly Run[];
  current?: Run;
  // The conversation up to the selected scenario, and a number that changes when the user moves elsewhere.
  items: Run[];
  seek: number;
  recording: "empty" | "saved" | "unavailable";
  error: string;
  recordings: GalleryRecording[];
};

export function createWorkflowGalleryPlayback(
  initial: number | undefined,
  scenarios: readonly { id: string }[],
  client: () => Promise<ReturnType<typeof createClient>>,
  publish: (state: WorkflowGalleryState) => void,
  navigate: (step: number) => void,
) {
  const saved = restore();
  const archive = galleryArchive<SavedWorkflow>(key);
  const restoreBranches = (state?: SavedWorkflow | null): Branch[] => [0, 1, 2].map(
    index => state?.branches[index] ?? { id: newGalleryRunId(), frames: [], accepted: false },
  );
  let branches = restoreBranches(saved);
  const count = scenarios.length;
  const indexOf = (state?: SavedWorkflow | null) => scenarios.findIndex(({ id }) => id === savedScenario(state));
  let generation = 0;
  let index = initial ?? Math.max(0, indexOf(saved));
  let cursor = saved && indexOf(saved) === index ? saved.cursor : -1;
  let seek = 0;
  let playing = false;
  let recording: WorkflowGalleryState["recording"] = branches.some(branch => branch.frames.length > 0) ? "saved" : "empty";
  let error = "";
  const stepAt = (position: number) => steps[scenarios[position].id];
  const branchIndex = () => stepAt(index).branch;

  function framesOf(position: number) {
    const { branch, part } = stepAt(position);
    const history = branches[branch].frames;
    const waiting = history.findIndex(frame => frame.status === "waiting");
    if (part === "whole") return history;
    if (part === "before-review") return waiting < 0 ? history : history.slice(0, waiting);
    if (waiting < 0) return [];
    return part === "review" ? history.slice(waiting, waiting + 1) : history.slice(waiting);
  }
  const frames = () => framesOf(index);

  function recorded(position: number) {
    const { branch, part } = stepAt(position);
    if (part === "before-review") return branches[branch].frames.some(frame => frame.status === "waiting");
    const last = framesOf(position).at(-1);
    return part === "review" ? !!last : last?.status === "completed" || last?.status === "rejected";
  }

  const subscriptions = new Map<number, () => void>();
  const connecting = new Set<number>();
  const deciding = new Set<number>();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopAt = count - 1;
  let closed = false;

  function render() {
    const currentFrames = frames();
    // The same run goes on from the previous scenario. A selected scenario that is not playing shows its recorded end.
    const before = index > 0 && stepAt(index - 1).branch === branchIndex() ? framesOf(index - 1).at(-1) : undefined;
    const current = currentFrames[cursor] ?? (!playing && recorded(index) ? currentFrames.at(-1) : undefined) ?? before;
    const previous = branches.slice(0, branchIndex()).map(branch => branch.frames.at(-1))
      .filter((run): run is Run => !!run && isTerminal(run.status));
    publish({
      index, playing, frames: currentFrames, current, items: current ? [...previous, current] : previous, seek,
      recording, error, recordings: archive.list().filter(item => item.id !== branches[0].id),
    });
  }

  function snapshot(): SavedWorkflow { return { scenario: scenarios[index].id, cursor, branches }; }

  function save() {
    try {
      recordingStorage().setItem(key, JSON.stringify(snapshot()));
      recording = branches.some(branch => branch.frames.length) ? "saved" : "empty";
    } catch {
      recording = "unavailable";
    }
  }

  function pause() {
    playing = false;
    clearTimeout(timer);
    timer = undefined;
    save();
    render();
  }

  function fail(reason: unknown) {
    if (closed) return;
    error = reason instanceof Error ? reason.message : String(reason);
    pause();
  }

  async function connect(branchNumber: number) {
    if (subscriptions.has(branchNumber) || connecting.has(branchNumber)) return;
    connecting.add(branchNumber);
    const branch = branches[branchNumber];
    const session = generation;
    save();
    try {
      const api = await client();
      if (closed || session !== generation) return;
      const run = branch.accepted
        ? await api.read(branch.id)
        : await api.create("pipeline", prompts[branchNumber], undefined, branch.id,
            branchNumber === 2 ? { workflow_execution: plannedWorkflowExample } : undefined);
      if (closed || session !== generation) return;
      branch.accepted = true;
      save();
      subscriptions.set(branchNumber, api.subscribe(run.id, frame => {
        if (session !== generation) return;
        if (frame.revision <= (branch.frames.at(-1)?.revision ?? -1)) return;
        branch.frames.push(frame);
        save();
        advance();
      }, () => {}));
    } catch (reason) {
      if (session === generation) fail(reason);
    } finally {
      if (session === generation) connecting.delete(branchNumber);
    }
  }

  async function decide(branchNumber: number) {
    if (deciding.has(branchNumber)) return;
    deciding.add(branchNumber);
    const session = generation;
    try {
      const api = await client();
      if (closed || session !== generation) return;
      const { id } = branches[branchNumber];
      try {
        await api.resume(id, stepAt(index).approve === true);
      } catch (reason) {
        if ((await api.read(id)).status === "waiting") throw reason;
      }
    } catch (reason) {
      if (session === generation) {
        deciding.delete(branchNumber);
        fail(reason);
      }
    }
  }

  function complete() {
    if (index >= stopAt) {
      pause();
      return;
    }
    const next = index + 1;
    timer = setTimeout(() => {
      timer = undefined;
      position(next);
      advance();
    }, 400);
  }

  function advance() {
    if (!playing || closed || timer !== undefined) return;
    const latest = branches[branchIndex()].frames.at(-1);
    if (frames().length > cursor + 1) {
      timer = setTimeout(() => {
        timer = undefined;
        cursor += 1;
        save();
        render();
        advance();
      }, 180);
      return;
    }
    if (latest?.status === "failed" || latest?.status === "cancelled") {
      fail(latest.error ?? `Execution ended with status ${latest.status}.`);
    } else if (latest && (isTerminal(latest.status) || (latest.status === "waiting" && stepAt(index).approve === undefined))) {
      complete();
    } else if (latest?.status === "waiting") {
      void connect(branchIndex());
      void decide(branchIndex());
    } else {
      void connect(branchIndex());
    }
  }

  function position(next: number, push = true) {
    index = next;
    cursor = -1;
    error = "";
    if (push) navigate(next);
    save();
    render();
  }

  function play(last = count - 1) {
    if (playing) return;
    // Earlier scenarios lead to this one, so any that never ran come first.
    const missing = Array.from({ length: index }, (_, position) => position).find(position => !recorded(position));
    if (missing !== undefined) position(missing);
    else if (cursor >= 0 && cursor === frames().length - 1) cursor = -1;
    stopAt = last;
    playing = true;
    error = "";
    render();
    advance();
  }

  function select(next: number, autoplay = false, push = true) {
    if (next < 0 || next >= count || closed) return;
    pause();
    seek += 1;
    position(next, push);
    if (autoplay) play(count - 1);
  }

  function switchSession(saved?: SavedWorkflow) {
    pause();
    try {
      if (connecting.size || branches.some(branch => branch.accepted || branch.frames.length)) {
        archive.archive(branches[0].id, snapshot());
      }
    } catch {
      error = "The current recording could not be archived.";
      render();
      return false;
    }
    generation += 1;
    seek += 1;
    for (const unsubscribe of subscriptions.values()) unsubscribe();
    subscriptions.clear();
    connecting.clear();
    deciding.clear();
    branches = restoreBranches(saved);
    index = Math.max(0, indexOf(saved));
    cursor = saved?.cursor ?? -1;
    error = "";
    navigate(index);
    save();
    render();
    return true;
  }

  render();
  return {
    select,
    play: (autoAdvance = true) => play(autoAdvance ? count - 1 : index),
    setAutoAdvance(enabled: boolean) {
      stopAt = enabled ? count - 1 : index;
    },
    newSession() { if (switchSession()) play(0); },
    openRecording(id: string) {
      const saved = archive.restore(id);
      if (saved && id !== branches[0].id) switchSession(saved);
    },
    pause,
    close() {
      closed = true;
      clearTimeout(timer);
      for (const unsubscribe of subscriptions.values()) unsubscribe();
    },
  };
}
