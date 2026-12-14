import { createClient, isTerminal, type Run } from "./index";
import { galleryArchive, type GalleryRecording } from "./gallery-recordings";

const legacyTurns = [
  { title: "Remember the document", prompt: "Remember this document title: LAN deployment guide" },
  { title: "To-do list appears", prompt: "Create a to-do list for the document we discussed." },
  { title: "Update task progress", prompt: "Mark the first task in that list complete and start the second." },
] as const;

type Scenario = { title: string; prompt: string; dependencies?: readonly (readonly [number, number])[] };

const diamond = [[0, 1], [0, 2], [1, 3], [2, 3]] as const;
export const galleryTurns: readonly Scenario[] = [
  { title: "Set the objective", prompt: "Remember this document title: LAN deployment guide" },
  { title: "Review the draft", prompt: "Review this draft excerpt and count its words: Bind the web server and verify LAN access" },
  { title: "Agree on the plan", prompt: "Suggest an update plan based on the draft review without creating tasks yet." },
  { title: "Create the to-do list", prompt: "Create a to-do list for the document we discussed." },
  { title: "Map task dependencies", prompt: "Review the task dependencies for the deployment guide.", dependencies: diamond },
  { title: "Update task progress", prompt: "Mark the first task in that list complete and start the second.",
    dependencies: [...diamond, [1, 2]] },
];

export type GalleryPlaybackState = {
  index: number;
  playing: boolean;
  items: Run[];
  error: string;
  scenarios: readonly Scenario[];
  recordings: GalleryRecording[];
  recording: "empty" | "saved" | "unavailable";
};

type Turn = {
  id: string;
  frames: Run[];
  requested: boolean;
  accepted: boolean;
};

type SavedPlayback = {
  scenarios?: readonly Scenario[];
  index: number;
  cursor: number;
  turns: Omit<Turn, "requested">[];
};

const recordingKey = "workbench.gallery.live-chat.v1";

function restoreRecording(): SavedPlayback | undefined {
  try {
    const raw = localStorage.getItem(recordingKey);
    if (!raw) return;
    const saved = JSON.parse(raw) as SavedPlayback;
    if (saved.turns?.length !== (saved.scenarios ?? legacyTurns).length || !Number.isInteger(saved.index)
      || !saved.turns[saved.index] || !Number.isInteger(saved.cursor)
      || saved.cursor < -1 || saved.cursor >= saved.turns[saved.index].frames?.length
      || !saved.turns.every(turn => typeof turn.id === "string" && Array.isArray(turn.frames))) return;
    return saved;
  } catch {
    return;
  }
}

export function newGalleryRunId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
  return hex.replace(/^(........)(....)(....)(....)(............)$/, "$1-$2-$3-$4-$5");
}

export function createGalleryPlayback(connection: string | ReturnType<typeof createClient>, publish: (state: GalleryPlaybackState) => void) {
  const client = typeof connection === "string" ? createClient(connection) : connection;
  const saved = restoreRecording();
  const archive = galleryArchive<SavedPlayback>(recordingKey);
  const freshTurns = () => galleryTurns.map(() => ({ id: newGalleryRunId(), frames: [], requested: false, accepted: false }));
  let scenarios: readonly Scenario[] = saved ? saved.scenarios ?? legacyTurns : galleryTurns;
  let turns: Turn[] = saved?.turns.map(turn => ({ ...turn, requested: false })) ?? freshTurns();
  let generation = 0;
  let index = saved?.index ?? 0;
  let cursor = saved?.cursor ?? -1;
  let playing = false;
  let stopAt = turns.length - 1;
  let error = "";
  let recording: GalleryPlaybackState["recording"] = saved ? "saved" : "empty";
  let closed = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let unsubscribe: (() => void) | undefined;

  function snapshot(): SavedPlayback {
    return { index, cursor, scenarios, turns: turns.map(({ id, frames, accepted }) => ({ id, frames, accepted })) };
  }

  function persist() {
    try {
      localStorage.setItem(recordingKey, JSON.stringify(snapshot()));
      recording = turns.some(turn => turn.frames.length) ? "saved" : "empty";
    } catch {
      recording = "unavailable";
    }
  }

  function render() {
    const previous = turns.slice(0, index).map(turn => turn.frames.at(-1))
      .filter((run): run is Run => run?.status === "completed");
    const current = turns[index].frames[cursor];
    publish({ index, playing, items: current ? [...previous, current] : previous, error, recording, scenarios, recordings: archive.list().filter(item => item.id !== turns[0].id) });
  }

  function pause() {
    playing = false;
    clearTimeout(timer);
    timer = undefined;
    persist();
    render();
  }

  function advance() {
    if (!playing || closed || timer !== undefined) return;
    const turn = turns[index];
    if (turn.frames.length > cursor + 1) {
      timer = setTimeout(() => {
        timer = undefined;
        const frame = turn.frames[++cursor];
        persist();
        if (isTerminal(frame.status) && frame.status !== "completed") {
          error = frame.error || `Execution ended with status ${frame.status}.`;
          pause();
        } else {
          render();
          advance();
        }
      }, 120);
    } else if (cursor >= 0 && turn.frames[cursor].status === "completed") {
      if (index === stopAt) {
        pause();
        return;
      }
      timer = setTimeout(() => {
        timer = undefined;
        index += 1;
        cursor = -1;
        persist();
        render();
        advance();
      }, 400);
    } else if (!turn.requested) {
      void submit(index);
    }
  }

  async function submit(step: number) {
    const turn = turns[step];
    const session = generation;
    turn.requested = true;
    persist();
    try {
      const scenario = scenarios[step];
      const previous = turns[step - 1]?.frames.at(-1);
      const tasks = previous?.workflow_tasks;
      const plan = previous?.workflow_plan;
      const dependencies = scenario.dependencies;
      if (!turn.accepted && dependencies && (!plan || !tasks
        || dependencies.some(([source, target]) => !tasks[source] || !tasks[target]))) {
        throw new Error("The preceding run did not provide the tasks for this plan.");
      }
      const update = dependencies && tasks && plan ? {
        workflow_plan_update: {
          expected_plan_revision: plan.plan_revision,
          dependencies: dependencies.map(([source, target]) => ({
            from_task_id: tasks[source].task_id, to_task_id: tasks[target].task_id,
          })),
        },
      } : undefined;
      const result = turn.accepted
        ? await client.read(turn.id)
        : await client.create("chat", scenario.prompt, step ? turns[0].id : undefined, turn.id, update);
      if (closed || session !== generation) return;
      turn.accepted = true;
      persist();
      unsubscribe?.();
      unsubscribe = client.subscribe(result.id, frame => {
        if (session !== generation) return;
        if (frame.revision <= (turn.frames.at(-1)?.revision ?? -1)) return;
        turn.frames.push(frame);
        persist();
        advance();
      }, () => {});
    } catch (reason) {
      if (closed || session !== generation) return;
      turn.requested = false;
      error = reason instanceof Error ? reason.message : String(reason);
      pause();
    }
  }

  function start(last: number) {
    if (playing || closed) return;
    const missing = turns.slice(0, index).findIndex(turn => turn.frames.at(-1)?.status !== "completed");
    if (missing >= 0) {
      index = missing;
      cursor = -1;
    } else if (turns[index].frames[cursor]?.status === "completed" && index === last) {
      cursor = -1;
    }
    error = "";
    stopAt = last;
    playing = true;
    persist();
    render();
    advance();
  }

  function switchSession(saved?: SavedPlayback) {
    pause();
    try {
      if (turns.some(turn => turn.accepted || turn.requested || turn.frames.length)) {
        archive.archive(turns[0].id, snapshot());
      }
    } catch {
      error = "The current recording could not be archived.";
      render();
      return false;
    }
    generation += 1;
    unsubscribe?.();
    unsubscribe = undefined;
    scenarios = saved ? saved.scenarios ?? legacyTurns : galleryTurns;
    turns = saved?.turns.map(turn => ({ ...turn, requested: false })) ?? freshTurns();
    index = saved?.index ?? 0;
    cursor = saved?.cursor ?? -1;
    error = "";
    persist();
    render();
    return true;
  }

  render();

  return {
    select(next: number, { autoplay = false } = {}) {
      if (next < 0 || next >= turns.length || closed) return;
      clearTimeout(timer);
      timer = undefined;
      playing = false;
      index = next;
      cursor = -1;
      error = "";
      if (autoplay) {
        start(next);
        return;
      }
      persist();
      render();
    },
    play: () => start(turns.length - 1),
    newSession() { if (switchSession()) start(0); },
    openRecording(id: string) {
      const saved = archive.restore(id);
      if (saved && id !== turns[0].id) switchSession(saved);
    },
    pause,
    close() {
      closed = true;
      clearTimeout(timer);
      unsubscribe?.();
    },
  };
}
