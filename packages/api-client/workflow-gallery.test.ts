import { test } from "node:test";
import assert from "node:assert/strict";
import { createWorkflowGalleryPlayback, type WorkflowGalleryState } from "./workflow-gallery-playback";
import { workflowScenarios } from "../design-tokens/workflow";
import type { createClient, Run } from "./index";

const key = "workbench.gallery.live-workflow.v2";
const at = (name: string) => workflowScenarios.findIndex(({ id }) => id === `pipeline.dag.${name}`);
const frame = (id: string, revision: number, status: Run["status"]) => ({ id, revision, status, workflow_nodes: {} }) as Run;

function storage(t: { after(fn: () => void): void }, saved?: unknown) {
  const values = new Map(saved ? [[key, JSON.stringify(saved)]] : []);
  const value = { getItem: (name: string) => values.get(name) ?? null, setItem: (name: string, text: string) => { values.set(name, text); } };
  Object.defineProperty(globalThis, "localStorage", { value, configurable: true });
  t.after(() => { Reflect.deleteProperty(globalThis, "localStorage"); });
}

function open(t: { after(fn: () => void): void }, client: unknown = {}, initial?: number) {
  const states: WorkflowGalleryState[] = [];
  const playback = createWorkflowGalleryPlayback(initial, workflowScenarios, async () => client as ReturnType<typeof createClient>,
    state => states.push(state), () => {});
  t.after(() => playback.close());
  return { playback, states, state: () => states.at(-1)! };
}

test("playing a late scenario first runs the ones that lead to it, as one conversation", async t => {
  storage(t);
  const log: string[] = [];
  const listeners = new Map<string, (run: Run) => void>();
  const client = {
    create: async (_kind: string, prompt: string, _thread: undefined, id: string) => { log.push(prompt.replace(/\s+/g, " ")); return { id }; },
    subscribe: (id: string, update: (run: Run) => void) => {
      listeners.set(id, update);
      update(frame(id, 1, "running"));
      update(frame(id, 2, "waiting"));
      return () => {};
    },
    resume: async (id: string, approved: boolean) => {
      log.push(approved ? "approve" : "reject");
      listeners.get(id)!(frame(id, 3, approved ? "completed" : "rejected"));
    },
  };
  const { playback, state, states } = open(t, client);
  playback.select(at("rejected"));
  assert.deepEqual(state().items, []);
  playback.play(false);
  while (state().playing) await new Promise(resolve => setTimeout(resolve, 50));

  assert.deepEqual(log, ["Review the local deployment checklist.", "approve", "Review the LAN access checklist.", "reject"]);
  assert.deepEqual([...new Set(states.map(item => item.index))], [0, at("rejected"), 1, 2, 3]);
  assert.deepEqual(state().items.map(run => run.status), ["completed", "rejected"]);
  assert.equal(state().index, at("rejected"));

  playback.select(at("node-inspection"));
  assert.deepEqual([state().current?.status, state().items.length], ["waiting", 1]);
});

test("a recording saved in the former order opens at the same scenario", t => {
  storage(t, { step: 4, cursor: 0, branches: [{ id: "a", accepted: true, frames: [frame("a", 1, "running"), frame("a", 2, "waiting")] }] });
  const { state } = open(t);
  assert.equal(state().index, at("node-inspection"));
  assert.equal(state().current?.status, "waiting");
});
