import { createClient, isTerminal, type Run } from "./index";
import { galleryArchive, recordingStorage, type GalleryRecording } from "./gallery-recordings";

const legacyTurns = [
  { title: "Remember the document", prompt: "Remember this document title: LAN deployment guide" },
  { title: "To-do list appears", prompt: "Create a to-do list for the document we discussed." },
  { id: "chat.progress", title: "Update task progress", prompt: "Mark the first task in that list complete and start the second." },
] as const;

export type Scenario = { id?: string; title: string; prompt: string; dependencies?: readonly (readonly [number, number])[] };

const diamond = [[0, 1], [0, 2], [1, 3], [2, 3]] as const;
export const galleryTurns: readonly Scenario[] = [
  { id: "chat.objective", title: "Set the objective", prompt: "Remember this document title: LAN deployment guide" },
  { id: "chat.review", title: "Review the draft", prompt: "Review this draft excerpt and count its words: Bind the web server and verify LAN access" },
  { id: "chat.plan", title: "Agree on the plan", prompt: "Suggest an update plan based on the draft review without creating tasks yet." },
  { id: "chat.todos", title: "Create the to-do list", prompt: "Create a to-do list for the document we discussed." },
  { id: "chat.dependencies", title: "Map task dependencies", prompt: "Review the task dependencies for the deployment guide.", dependencies: diamond },
  { id: "chat.progress", title: "Update task progress", prompt: "Mark the first task in that list complete and start the second.",
    dependencies: [...diamond, [1, 2]] },
  { id: "chat.reasoning", title: "Stream reasoning", prompt: "Think through what is left in the deployment guide and summarize it." },
];

export const chatSources = [
  "packages/api-client/gallery-playback.ts",
  "apps/ui/next/app/gallery/live-chat-gallery.tsx",
  "apps/ui/next/components/agent/run-presentation.tsx",
  "apps/ui/next/components/agent/reasoning-block.tsx",
  "apps/ui/vue/src/components/agent/LiveChatGallery.vue",
  "apps/ui/vue/src/components/agent/ReasoningBlock.vue",
  "apps/ui/vue/src/components/agent/ToolTrace.vue",
  "core/src/agent_workbench_core/runtime.py",
];

export function galleryState(run?: Run, plan = run) {
  return JSON.stringify({
    thread_id: run?.thread_id, run_id: run?.id, status: run?.status ?? "idle",
    revision: run?.revision, reasoning: run?.reasoning || undefined,
    reasoning_active: run?.reasoning_active || undefined,
    reasoning_duration_ms: run?.reasoning_duration_ms,
    tools: run?.tools, todos: plan?.workflow_tasks ?? plan?.todos ?? [],
    workflow_plan: plan?.workflow_plan, nodes: run?.workflow_nodes, results: run?.workflow_results,
  }, null, 2);
}

export type GalleryPlaybackState = {
  index: number;
  playing: boolean;
  // The conversation up to the selected scenario.
  items: Run[];
  // The last item, when it belongs to the selected scenario.
  current?: Run;
  // Changes when the user moves to another place, so the conversation opens there instead of scrolling on.
  seek?: number;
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

// Each Gallery tab keeps its own recording and archive under its own key.
export type GalleryPlaybackOptions = {
  key: string;
  scenarios: readonly Scenario[];
  // Recordings saved before scenarios were stored with them used this list.
  legacy?: readonly Scenario[];
  // The tab draws A2UI surfaces, so its runs may use the surface tools.
  surfaces?: boolean;
  // Drop a recording whose scenario list is no longer the current one.
  latest?: boolean;
  // How many earlier recordings stay in the browser. All of them by default.
  keep?: number;
  // Runs after a reply is complete and on screen. Playback waits for it before it moves on.
  settled?: (run: Run) => Promise<unknown>;
};

export const chatPlayback: GalleryPlaybackOptions = {
  key: "workbench.gallery.live-chat.v1", scenarios: galleryTurns, legacy: legacyTurns,
};

function restoreRecording({ key, scenarios, legacy = scenarios, latest }: GalleryPlaybackOptions): SavedPlayback | undefined {
  try {
    const raw = recordingStorage().getItem(key);
    if (!raw) return;
    const saved = JSON.parse(raw) as SavedPlayback;
    const list = (items?: readonly Scenario[]) => JSON.stringify(items?.map(({ id, prompt }) => [id, prompt]));
    if (latest && list(saved.scenarios) !== list(scenarios)) return;
    if (saved.turns?.length !== (saved.scenarios ?? legacy).length || !Number.isInteger(saved.index)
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

export function createGalleryPlayback(connection: string | ReturnType<typeof createClient>, publish: (state: GalleryPlaybackState) => void,
  navigate?: (step: number) => void, initial?: number, options: GalleryPlaybackOptions = chatPlayback) {
  const client = typeof connection === "string" ? createClient(connection) : connection;
  const { key, scenarios: current, legacy = current, surfaces, keep, settled } = options;
  const saved = restoreRecording(options);
  const archive = galleryArchive<SavedPlayback>(key, keep);
  const freshTurns = () => current.map(() => ({ id: newGalleryRunId(), frames: [], requested: false, accepted: false }));
  let scenarios: readonly Scenario[] = saved ? saved.scenarios ?? legacy : current;
  let turns: Turn[] = saved?.turns.map(turn => ({ ...turn, requested: false })) ?? freshTurns();
  let generation = 0;
  let index = initial !== undefined && scenarios[initial] ? initial : saved?.index ?? 0;
  let cursor = saved?.index === index ? saved.cursor : -1;
  let playing = false;
  let seek = 0;
  let stopAt = turns.length - 1;
  let error = "";
  let recording: GalleryPlaybackState["recording"] = saved ? "saved" : "empty";
  let closed = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let unsubscribe: (() => void) | undefined;
  // The completed frame that `settled` is working on, and the one it finished.
  let settling: Run | undefined;
  let settledFrame: Run | undefined;

  function snapshot(): SavedPlayback {
    return { index, cursor, scenarios, turns: turns.map(({ id, frames, accepted }) => ({ id, frames, accepted })) };
  }

  function persist() {
    try {
      recordingStorage().setItem(key, JSON.stringify(snapshot()));
      recording = turns.some(turn => turn.frames.length) ? "saved" : "empty";
    } catch {
      recording = "unavailable";
    }
  }

  function render() {
    const previous = turns.slice(0, index).map(turn => turn.frames.at(-1))
      .filter((run): run is Run => run?.status === "completed");
    // A selected scenario that is not playing yet shows its recorded reply, like following a link into the conversation.
    const recorded = turns[index].frames.at(-1);
    const current = turns[index].frames[cursor]
      ?? (!playing && recorded?.status === "completed" ? recorded : undefined);
    publish({ index, playing, items: current ? [...previous, current] : previous, current, seek, error, recording, scenarios, recordings: archive.list().filter(item => item.id !== turns[0].id) });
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
        settledFrame = undefined;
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
      const frame = turn.frames[cursor];
      if (settled && settledFrame !== frame) {
        if (settling === frame) return;
        settling = frame;
        const finish = () => {
          if (settling !== frame) return;
          settling = undefined;
          settledFrame = frame;
          advance();
        };
        void settled(frame).then(finish, finish);
        return;
      }
      if (index === stopAt) {
        pause();
        return;
      }
      timer = setTimeout(() => {
        timer = undefined;
        index += 1;
        navigate?.(index);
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
        : await client.create("chat", scenario.prompt, step ? turns[0].id : undefined, turn.id, { ...update, surfaces });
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
      navigate?.(index);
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
    seek += 1;
    unsubscribe?.();
    unsubscribe = undefined;
    scenarios = saved ? saved.scenarios ?? legacy : current;
    turns = saved?.turns.map(turn => ({ ...turn, requested: false })) ?? freshTurns();
    index = saved?.index ?? 0;
    navigate?.(index);
    cursor = saved?.cursor ?? -1;
    error = "";
    persist();
    render();
    return true;
  }

  render();

  return {
    select(next: number, autoplay = false, push = true) {
      if (next < 0 || next >= turns.length || closed) return;
      clearTimeout(timer);
      timer = undefined;
      playing = false;
      seek += 1;
      index = next;
      if (push) navigate?.(index);
      cursor = -1;
      error = "";
      if (autoplay) {
        start(turns.length - 1);
        return;
      }
      persist();
      render();
    },
    play: (autoAdvance = true) => start(autoAdvance ? turns.length - 1 : index),
    setAutoAdvance(enabled: boolean) {
      stopAt = enabled ? turns.length - 1 : index;
    },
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

// Holds a replay at one message, like following a link to it, until the reader takes over.
// Images, videos and code above the message can load at any time, so each change of height moves it back.
export function holdMessage(messageId: string, scroll: () => void) {
  const viewport = document.querySelector(`[data-message-id="${CSS.escape(messageId)}"]`)
    ?.closest('[data-slot="message-scroller-viewport"]');
  if (!viewport?.firstElementChild) return () => {};
  const reader = ["wheel", "touchstart", "pointerdown", "keydown"];
  const scroller = viewport.parentElement ?? viewport;
  const sizes = new ResizeObserver(scroll);
  const release = () => {
    sizes.disconnect();
    for (const event of reader) scroller.removeEventListener(event, release);
  };
  for (const event of reader) scroller.addEventListener(event, release, { passive: true });
  sizes.observe(viewport);
  sizes.observe(viewport.firstElementChild);
  scroll();
  return release;
}
