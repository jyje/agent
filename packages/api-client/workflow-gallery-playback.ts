import { createClient, isTerminal, type Run, type WorkflowExecution } from "./index";
import { newGalleryRunId } from "./gallery-playback";
import { galleryArchive, type GalleryRecording } from "./gallery-recordings";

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

type Branch = { id: string; frames: Run[]; accepted: boolean };
type SavedWorkflow = { step: number; cursor: number; branches: Branch[] };
const key = "workbench.gallery.live-workflow.v2";
function restore() {
  try {
    const current = localStorage.getItem(key);
    if (current) return JSON.parse(current) as SavedWorkflow;
    const legacy = JSON.parse(localStorage.getItem("workbench.gallery.live-workflow.v1") ?? "null");
    if (!legacy) return null;
    const ids = ["parallel", "approval", "approved", "rejected", "node-inspection"];
    return { step: ids.indexOf(legacy.scenario?.split(".").at(-1)), cursor: Number(legacy.cursor),
      branches: legacy.branches as Branch[] };
  } catch {
    return null;
  }
}
export type WorkflowGalleryState = {
  index: number;
  playing: boolean;
  frames: readonly Run[];
  current?: Run;
  recording: "empty" | "saved" | "unavailable";
  error: string;
  recordings: GalleryRecording[];
};

export function createWorkflowGalleryPlayback(
  initial: number | undefined,
  count: number,
  plannedIndex: number,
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
  let generation = 0;
  let index = initial ?? (saved && saved.step >= 0 && saved.step < count ? saved.step : 0);
  let cursor = saved?.step === index ? saved.cursor : -1;
  let playing = false;
  let recording: WorkflowGalleryState["recording"] = branches.some(branch => branch.frames.length > 0) ? "saved" : "empty";
  let error = "";
  const branchIndex = () => index === plannedIndex ? 2 : index === 3 ? 1 : 0;
  function frames() {
    const history = branches[branchIndex()].frames;
    const waiting = history.findIndex(frame => frame.status === "waiting");
    switch (index) {
      case 0: return waiting < 0 ? history : history.slice(0, waiting);
      case 1:
      case 4: return waiting < 0 ? [] : history.slice(waiting, waiting + 1);
      case 2: return waiting < 0 ? [] : history.slice(waiting);
      default: return history;
    }
  }
  const subscriptions = new Map<number, () => void>();
  const connecting = new Set<number>();
  const deciding = new Set<number>();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopAt = count - 1;
  let closed = false;

  function render() {
    const currentFrames = frames();
    publish({ index, playing, frames: currentFrames, current: currentFrames[cursor], recording, error, recordings: archive.list().filter(item => item.id !== branches[0].id) });
  }

  function snapshot(): SavedWorkflow { return { step: index, cursor, branches }; }

  function save() {
    try {
      localStorage.setItem(key, JSON.stringify(snapshot()));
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
        : await api.create("pipeline", "Review the   local deployment checklist.", undefined, branch.id,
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
        await api.resume(id, branchNumber === 0);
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
    } else if (latest && (isTerminal(latest.status) || (latest.status === "waiting" && [0, 1, 4].includes(index)))) {
      complete();
    } else if (latest?.status === "waiting" && (index === 2 || index === 3)) {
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
    if (cursor >= 0 && cursor === frames().length - 1) cursor = -1;
    stopAt = last;
    playing = true;
    error = "";
    render();
    advance();
  }

  function select(next: number, autoplay = false, push = true) {
    if (next < 0 || next >= count || closed) return;
    pause();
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
    for (const unsubscribe of subscriptions.values()) unsubscribe();
    subscriptions.clear();
    connecting.clear();
    deciding.clear();
    branches = restoreBranches(saved);
    index = saved?.step ?? 0;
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
