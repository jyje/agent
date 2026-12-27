import { test } from "node:test";
import assert from "node:assert/strict";
import { createGalleryPlayback, type GalleryPlaybackState } from "./gallery-playback";
import { createGalleryTests, initialTestState, runChecks, testReport, testScenarios, testSummary } from "./gallery-tests";
import type { createClient, Run } from "./index";

const reply = {} as HTMLElement;
const finished = { id: "r", status: "completed", output: "" } as Run;

function memoryStorage(t: { after(fn: () => void): void }) {
  const values = new Map<string, string>();
  const storage = { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value); } };
  Object.defineProperty(globalThis, "localStorage", { value: storage, configurable: true });
  t.after(() => { Reflect.deleteProperty(globalThis, "localStorage"); });
  return values;
}

test("scenarios and checks have their own stable IDs", () => {
  const ids = testScenarios.map(scenario => scenario.id);
  assert.equal(new Set(ids).size, ids.length);
  for (const { id, checks } of testScenarios) {
    assert.match(id, /^tests\./);
    assert.ok(checks.length);
    assert.equal(new Set(checks.map(check => check.id)).size, checks.length);
  }
  assert.equal(testSummary(initialTestState.results).pending, testScenarios.flatMap(scenario => scenario.checks).length);
  assert.equal(JSON.parse(testReport(initialTestState)).status, "idle");
});

test("a check passes late, fails with its reason, and never passes by throwing", async () => {
  let attempts = 0;
  const results = await runChecks([
    { id: "late", label: "", test: () => ++attempts > 1 || "Not yet" },
    { id: "wrong", label: "", test: () => "expected 2, found 1" },
    { id: "broken", label: "", test: () => { throw new Error("no element"); } },
  ], reply, finished, new Set(), true, 1500);
  assert.deepEqual(results, {
    late: { status: "passed" },
    wrong: { status: "failed", detail: "expected 2, found 1" },
    broken: { status: "failed", detail: "no element" },
  });
});

test("a streaming check fails when it was never seen and is skipped without streamed frames", async () => {
  const checks = [{ id: "a", label: "", stream: () => true }, { id: "b", label: "", stream: () => true }];
  const streamed = await runChecks(checks, reply, finished, new Set(["a"]), true);
  assert.deepEqual([streamed.a.status, streamed.b.status], ["passed", "failed"]);
  const replayed = await runChecks(checks, reply, finished, new Set(), false);
  assert.deepEqual([replayed.a.status, replayed.b.status], ["skipped", "skipped"]);
});

test("playback waits for the checks before the next scenario starts", async t => {
  memoryStorage(t);
  const created: string[] = [];
  const client = {
    create: async (_kind: string, prompt: string, _thread: string | undefined, id: string) => { created.push(prompt); return { id } as Run; },
    subscribe: (id: string, update: (run: Run) => void) => {
      update({ ...finished, id, revision: 1 });
      return () => {};
    },
  } as unknown as ReturnType<typeof createClient>;
  let release = () => {};
  const settled: string[] = [];
  const states: GalleryPlaybackState[] = [];
  const playback = createGalleryPlayback(client, state => states.push(state), undefined, undefined, {
    key: "test", scenarios: [{ title: "One", prompt: "one" }, { title: "Two", prompt: "two" }],
    settled: run => { settled.push(run.id); return new Promise<void>(resolve => { release = resolve; }); },
  });
  t.after(() => playback.close());
  playback.play();
  await new Promise(resolve => setTimeout(resolve, 700));
  assert.deepEqual(created, ["one"]);
  assert.equal(settled.length, 1);
  release();
  await new Promise(resolve => setTimeout(resolve, 700));
  assert.deepEqual(created, ["one", "two"]);
  assert.equal(states.at(-1)?.playing, true);
  release();
  await new Promise(resolve => setTimeout(resolve, 50));
  assert.equal(states.at(-1)?.playing, false);
});

test("a selected scenario opens in its conversation and still replays from the start", async t => {
  memoryStorage(t);
  const client = {
    create: async (_kind: string, _prompt: string, _thread: string | undefined, id: string) => ({ id }) as Run,
    subscribe: (id: string, update: (run: Run) => void) => {
      update({ ...finished, id, status: "running", revision: 1 });
      update({ ...finished, id, revision: 2 });
      return () => {};
    },
  } as unknown as ReturnType<typeof createClient>;
  let state!: GalleryPlaybackState;
  const playback = createGalleryPlayback(client, next => { state = next; }, undefined, undefined, {
    key: "test", scenarios: [{ title: "One", prompt: "one" }, { title: "Two", prompt: "two" }, { title: "Three", prompt: "three" }],
  });
  t.after(() => playback.close());
  playback.select(1);
  assert.deepEqual([state.items.length, state.current], [0, undefined]);
  playback.setAutoAdvance(false);
  playback.play(false);
  while (state.playing) await new Promise(resolve => setTimeout(resolve, 50));
  assert.equal(state.items.length, 2);

  const before = state.seek;
  playback.select(0);
  assert.equal(state.items.length, 1);
  assert.equal(state.current, state.items[0]);
  playback.select(2);
  // Nothing is recorded for the third one yet, so the conversation ends where it will start.
  assert.deepEqual([state.items.length, state.current], [2, undefined]);
  assert.notEqual(state.seek, before);
  playback.select(1);
  assert.deepEqual([state.items.length, state.current?.status, state.playing], [2, "completed", false]);
  playback.play(false);
  assert.deepEqual([state.items.length, state.current], [1, undefined]);
  playback.pause();
});

test("a new session clears the test workspace, and only that one", async t => {
  memoryStorage(t);
  const calls: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit = {}) => {
    assert.equal(new Headers(init.headers).get("X-Agent-Workspace"), "tests");
    calls.push(`${init.method ?? "GET"} ${url}`);
    if (init.method === "POST") {
      assert.equal(new Headers(init.headers).get("X-Agent-Provider"), "fake");
      return Response.json({ detail: "stop here" }, { status: 503 });
    }
    return Response.json(init.method === "DELETE" ? { ok: true } : { sessions: [{ id: "old" }], traces: [], spans: [] });
  });
  let state = initialTestState;
  const tests = createGalleryTests("/api", next => { state = next; }, { preview: () => null });
  t.after(() => tests.close());
  await tests.newSession();
  await new Promise(resolve => setTimeout(resolve, 20));
  assert.deepEqual(calls, ["GET /api/observability", "DELETE /api/sessions/old", "POST /api/runs"]);
  assert.equal(state.error, "stop here");
  assert.equal(state.playing, false);
});
