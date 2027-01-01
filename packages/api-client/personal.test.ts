import { test } from "node:test";
import assert from "node:assert/strict";
import { setTimeout as wait } from "node:timers/promises";
import { authLocked, authPending, createPersonal, defaults, discoveryChange, inference, providerMark, reconnectNotice, runMetaDetails, runModelMeta, spanTree, traceUsage, visibleMethods, workspaceSummary } from "./personal";
import { galleryArchive, keepRecordingsInMemory } from "./gallery-recordings";
import { attachmentPrompt, promptParts, readAttachments, submitStatus } from "./index";

function fixture(options: { managed?: boolean; missing?: boolean; denied?: boolean; remote?: boolean } = {}) {
  const tab = new Map<string, string>();
  const paths: string[] = [];
  Object.assign(globalThis, {
    window: Object.assign(new EventTarget(), { isSecureContext: true }),
    location: { origin: options.remote ? "https://example.org" : "http://localhost:3000" },
    sessionStorage: {
      getItem: (key: string) => tab.get(key),
      setItem: (key: string, id: string) => tab.set(key, id),
      removeItem: (key: string) => tab.delete(key),
    },
    fetch: async (path: string) => {
      paths.push(path);
      if (path.endsWith("/default")) return Response.json({ managed: !!options.managed });
      if (path.endsWith("/codex/device?restore=true")) {
        return Response.json(options.missing ? { available: false } : { handle: "test-grant" });
      }
      if (path.endsWith("/status")) return Response.json(options.denied ? { other: "Other" } : { model1: "Model 1" });
      if (path.endsWith("/observability")) return Response.json({ spans: [], trace: "trace" });
      if (path.endsWith("/disconnect")) return Response.json({ ok: true });
      throw Error("Unexpected request");
    },
  });
  let state = defaults;
  const open = () => createPersonal("/api", () => {}, next => { state = next; });
  return { tab, paths, open, state: () => state };
}

test("an unreachable API is explained instead of showing the browser's fetch error", async () => {
  const f = fixture();
  const ui = f.open();
  globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
  await ui.connect("codex", "", true);
  assert.equal(f.state().connections.codex?.error, "Could not reach the API. Check that it is running, then retry.");
  ui.close();
});

test("only the sign-in check leaves the browser before the server answers", async t => {
  const id = "11111111-1111-4111-8111-111111111111";
  const saved = JSON.stringify({ sessions: [{ id, title: "Private title", runs: [id] }], ratings: {}, locale: "ko" });
  const stored = new Map<string, string>();
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
    getItem: (key: string) => stored.get(key) ?? null, setItem: (key: string, value: string) => stored.set(key, value),
  } });
  t.after(() => { Reflect.deleteProperty(globalThis, "localStorage"); });

  async function visit(answer: () => Response) {
    stored.set("agent:personal:v1", saved);
    const f = fixture();
    let release!: () => void;
    const held = new Promise<void>(resolve => { release = resolve; });
    const paths: string[] = [];
    globalThis.fetch = (async (path: string) => {
      paths.push(path);
      if (!path.endsWith("/providers/default")) return Response.json({ detail: "Authentication required." }, { status: 401 });
      await held;
      return answer();
    }) as typeof fetch;
    const api = f.open();
    const opened = api.open(id);
    const connected = api.connect("codex", "", true);
    assert.equal(await api.start("chat", "blocked"), false);
    await wait(20);
    assert.deepEqual(paths, ["/api/providers/default"]);
    assert.deepEqual([authPending(f.state()), f.state().sessions, f.state().locale], [true, [], "ko"]);
    assert.equal(stored.get("agent:personal:v1"), saved);
    release();
    await Promise.all([opened, connected]);
    await wait(20);
    api.close();
    return { state: f.state(), paths: paths.slice(1) };
  }

  const locked = await visit(() => Response.json({ managed: true, persistent: true, auth_required: true, authenticated: false }));
  assert.equal(authLocked(locked.state), true);
  assert.deepEqual(locked.state.sessions, []);
  assert.equal(locked.paths.some(path => /sessions|runs|catalog|runtime/.test(path)), false);

  const offline = await visit(() => { throw new TypeError("Failed to fetch"); });
  assert.deepEqual([offline.state.loaded, authPending(offline.state), offline.state.sessions, offline.paths], [true, true, [], []]);

  // An open server without its own storage still gets the sessions that this browser kept.
  const open = await visit(() => Response.json({ managed: false }));
  assert.equal(open.state.sessions[0]?.title, "Private title");
});

test("reload restores only the chosen local Codex model and never submits a prompt", async () => {
  const f = fixture();
  const first = f.open();
  await first.connect("codex", "", true);
  first.choose(f.state().models.find(m => m.provider === "codex")!);
  assert.deepEqual([...f.tab.values()], ["model1"]);
  const hide = new Event("pagehide");
  window.dispatchEvent(hide);
  first.close();
  const next = f.open();
  assert.equal(await next.start("chat", "blocked"), false);
  await wait(650);
  assert.equal(f.state().model.label, "Model 1");
  assert.equal(f.state().reconnect, undefined);
  assert.equal(f.paths.some(p => /copilot|runs/.test(p)), false);
  next.toggle("codex", false);
  assert.equal(f.tab.size, 0);
  assert.equal(f.paths.filter(p => p.endsWith("disconnect")).length, 2);
  next.close();
});

for (const options of [{ missing: true }, { denied: true }]) {
  test("block submission when the login or the selected model is missing " + JSON.stringify(options), async () => {
    const f = fixture(options);
    f.tab.set("agent:codex-model:v1", "model1");
    const api = f.open();
    await wait(650);
    assert.equal(reconnectNotice(f.state(), { unavailable: "denied", reconnectModel: "login" }),
      options.missing ? "login" : "denied");
    assert.equal(await api.start("chat", "blocked"), false);
    assert.equal(await api.decide(true), false);
    assert.equal(f.paths.some(p => p.includes("/runs") || p.endsWith("/device")), false);
    api.choose(defaults.model);
    assert.equal(f.tab.size, 0);
    api.close();
  });
}

test("skip local credentials on managed and remote servers", async () => {
  for (const options of [{ managed: true }, { remote: true }]) {
    const f = fixture(options);
    f.tab.set("agent:codex-model:v1", "model1");
    const api = f.open();
    await wait(0);
    assert.deepEqual(f.paths, ["/api/providers/default", "/api/runtime",
      ...(options.managed ? ["/api/providers/catalog"] : [])]);
    assert.equal(f.state().model.provider, options.managed ? "server" : "fake");
    api.close();
  }
});

test("a closed trace cannot overwrite a new selection or continue polling", async () => {
  const f = fixture();
  const api = f.open();
  const stop = api.followTrace("old", "running");
  stop();
  const end = api.followTrace("current", "completed");
  await wait(1100);
  assert.deepEqual(Object.keys(f.state().observations), ["current"]);
  assert.equal(f.paths.filter(path => path.endsWith("observability")).length, 2);
  end();
  api.close();
});

test("a finished inference nests under its parent when that span arrives", () => {
  const child = { id: "child", name: "model.generate", parent: "parent", failed: false, duration_ms: 5 };
  const trace = { session: "session", trace: "trace", spans: [child] };
  assert.equal(spanTree(trace)[0].depth, 0);
  const parent = { id: "parent", name: "task.review", failed: false, duration_ms: 10 };
  assert.deepEqual(spanTree({ ...trace, spans: [child, parent] }).map(s => [s.id, s.depth]),
    [["parent", 0], ["child", 1]]);
});

test("private HTTP addresses are always trusted and can save device grants locally", async () => {
  const f = fixture();
  Object.assign(window, { isSecureContext: false });
  Object.assign(location, { protocol: "http:", hostname: "10.0.10.13", origin: "http://10.0.10.13:1420" });
  const api = f.open();
  assert.equal(api.localDevices, true);
  assert.equal(f.state().trustPrivateHttp, true);
  await api.connect("codex");
  assert.equal(f.paths.at(-1), "/api/providers/codex/device");
  assert.equal(f.tab.size, 0);
  api.close();
  Object.assign(location, { hostname: "172.32.0.1", origin: "http://172.32.0.1" });
  const publicApp = f.open();
  assert.equal(publicApp.privateOrigin, "");
  assert.notEqual(f.state().trustPrivateHttp, true);
  const before = f.paths.length;
  await publicApp.connect("codex");
  assert.equal(f.paths.slice(before).includes("/api/providers/codex/device"), false);
  publicApp.close();
});

test("persistent direct server hydrates sessions, stats, and active pending approval without starting inference", async () => {
  // Legacy orbit:active-session:v1 key migrates automatically to agent:active-session:v1.
  const tab = new Map<string, string>([["orbit:active-session:v1", "thread-1"]]);
  const store = new Map<string, string>();
  const paths: string[] = [];
  const waitingRun = {
    id: "run-2", thread_id: "thread-1", kind: "chat", prompt: "Plan review", status: "waiting",
    output: "", approval: "Run 4 planned tasks?", provider: "fake", model_label: "FakeLLM",
    tools: ["write_todos", "propose_workflow"], revision: 3,
  };
  const priorRun = {
    id: "run-1", thread_id: "thread-1", kind: "chat", prompt: "Hello", status: "completed",
    output: "Hi", provider: "fake", model_label: "FakeLLM", tools: [], revision: 2,
  };
  Object.assign(globalThis, {
    window: Object.assign(new EventTarget(), { isSecureContext: true }),
    location: { origin: "http://localhost:3000", protocol: "http:", hostname: "localhost" },
    localStorage: {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => store.set(k, v),
    },
    sessionStorage: {
      getItem: (k: string) => tab.get(k) ?? null,
      setItem: (k: string, v: string) => tab.set(k, v),
      removeItem: (k: string) => tab.delete(k),
    },
    fetch: async (path: string) => {
      paths.push(path);
      if (path.endsWith("/providers/default")) {
        return Response.json({ chat: "fake", pipeline: "none", managed: false, persistent: true, auth_required: false, authenticated: true });
      }
      if (path.endsWith("/sessions")) {
        return Response.json({
          sessions: [{ id: "thread-1", title: "Hello", kind: "chat", status: "waiting", runs: ["run-1", "run-2"] }],
          ratings: { "run-1": { value: 1, sync: "local" } },
          stats: { runs: 2, waiting: 1, calls: 3, input_tokens: 120, output_tokens: 45, total_tokens: 165, helpful: 1, unhelpful: 0 },
        });
      }
      if (path.endsWith("/runs/run-2")) return Response.json(waitingRun);
      if (path.endsWith("/runs/run-1")) return Response.json(priorRun);
      if (path.endsWith("/runs/run-2/events")) return new Response("", { status: 200 });
      throw Error("Unexpected request: " + path);
    },
  });
  let ui = defaults;
  let runState: any;
  const api = createPersonal("/api", next => { runState = next; }, next => { ui = next; });
  await wait(40);
  assert.equal(ui.sessions.length, 1);
  assert.equal(ui.sessions[0].status, "waiting");
  assert.equal(runState?.run?.id, "run-2");
  assert.equal(runState?.history?.length, 1);
  const summary = workspaceSummary(ui);
  assert.equal(summary.total_tokens, 165);
  assert.equal(summary.approvalRate, 100);
  assert.equal(paths.some(p => p === "/api/runs"), false);
  assert.equal(traceUsage({ session: "s", trace: "t", spans: [
    { id: "1", name: "model.generate", duration_ms: 4, failed: false, inference: { model: "m", provider: "fake", input_tokens: 10, output_tokens: 5, tools: [] } },
  ] }).total_tokens, 15);
  api.reset();
  assert.equal(tab.has("agent:active-session:v1"), false);
  assert.equal(tab.has("orbit:active-session:v1"), false);
  api.close();
});

test("opening a session by thread_id on startup waits for session hydration and overrides stale activeSession", async () => {
  const tab = new Map<string, string>([["agent:active-session:v1", "thread-stale"]]);
  const paths: string[] = [];
  Object.assign(globalThis, {
    window: Object.assign(new EventTarget(), { isSecureContext: true }),
    location: { origin: "http://localhost:1420", protocol: "http:", hostname: "localhost" },
    sessionStorage: {
      getItem: (k: string) => tab.get(k) ?? null,
      setItem: (k: string, v: string) => { tab.set(k, v); },
      removeItem: (k: string) => { tab.delete(k); },
    },
    fetch: async (path: string) => {
      paths.push(path);
      if (path.endsWith("/providers/default")) {
        return Response.json({ chat: "fake", pipeline: "none", managed: false, persistent: true, auth_required: false, authenticated: true });
      }
      if (path.endsWith("/providers/saved")) return Response.json({ providers: [] });
      if (path.endsWith("/sessions")) {
        await wait(20);
        return Response.json({
          sessions: [
            { id: "thread-stale", title: "Stale", kind: "chat", status: "completed", runs: ["run-stale"] },
            { id: "thread-target", title: "Target", kind: "chat", status: "completed", runs: ["run-target-1", "run-target-2"] },
          ],
          ratings: {},
          stats: { runs: 3, waiting: 0, calls: 0, input_tokens: 0, output_tokens: 0, total_tokens: 0, helpful: 0, unhelpful: 0 },
        });
      }
      if (path.endsWith("/runs/run-target-1")) {
        return Response.json({ id: "run-target-1", thread_id: "thread-target", kind: "chat", status: "completed", prompt: "First", output: "One", provider: "fake" });
      }
      if (path.endsWith("/runs/run-target-2")) {
        return Response.json({ id: "run-target-2", thread_id: "thread-target", kind: "chat", status: "completed", prompt: "Second", output: "Two", provider: "fake" });
      }
      throw Error("Unexpected request: " + path);
    },
  });
  let runState: any;
  const api = createPersonal("/api", next => { runState = next; }, () => {});
  const loaded = await api.open("thread-target");
  assert.equal(loaded, true);
  assert.equal(runState?.run?.id, "run-target-2");
  assert.equal(runState?.run?.thread_id, "thread-target");
  assert.equal(runState?.history?.length, 1);
  assert.equal(paths.some(p => p.endsWith("/runs/thread-target")), false);
  assert.equal(paths.some(p => p.endsWith("/runs/run-stale")), false);
  api.close();
});

test("required access token blocks execution until sign-in and clears state on sign-out", async () => {
  let authed = false;
  Object.assign(globalThis, {
    window: Object.assign(new EventTarget(), { isSecureContext: true }),
    location: { origin: "http://localhost:3000", protocol: "http:", hostname: "localhost" },
    sessionStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    fetch: async (path: string, init?: RequestInit) => {
      if (path.endsWith("/providers/default")) {
        return Response.json({ chat: "fake", pipeline: "none", managed: false, persistent: true, auth_required: true, authenticated: authed });
      }
      if (path.endsWith("/auth/session")) {
        const body = JSON.parse(String(init?.body || "{}"));
        if (body.token !== "secret-alice") return Response.json({ detail: "Invalid access token." }, { status: 401 });
        authed = true;
        return Response.json({ authenticated: true, user: "alice" });
      }
      if (path.endsWith("/sessions")) {
        return Response.json({
          sessions: [{ id: "t-alice", title: "Alice chat", kind: "chat", status: "completed", runs: ["r-alice"] }],
          ratings: {},
          stats: { runs: 1, waiting: 0, calls: 1, input_tokens: 20, output_tokens: 10, total_tokens: 30, helpful: 0, unhelpful: 0 },
          user: "alice",
        });
      }
      if (path.endsWith("/auth/logout")) {
        authed = false;
        return Response.json({ authenticated: false, user: null });
      }
      throw Error("Unexpected request: " + path);
    },
  });
  let ui = defaults;
  const api = createPersonal("/api", () => {}, next => { ui = next; });
  await wait(20);
  assert.equal(await api.start("chat", "blocked"), false);
  assert.equal(reconnectNotice(ui, { unavailable: "u", reconnectModel: "r", authRequired: "need-token" }), "need-token");
  assert.equal(await api.signIn("wrong"), false);
  assert.equal(ui.auth?.error, "Invalid access token.");
  assert.equal(await api.signIn("secret-alice"), true);
  assert.equal(ui.auth?.user, "alice");
  assert.equal(ui.sessions[0].id, "t-alice");
  await api.signOut();
  assert.equal(ui.auth?.authenticated, false);
  assert.equal(ui.sessions.length, 0);
  api.close();
});

test("a redirect sign-in keeps the page, explains a failure once and returns when the session ends", async () => {
  let authed = false;
  const visited: string[] = [];
  const replaced: string[] = [];
  const location = {
    origin: "https://agent.example.com", protocol: "https:", hostname: "agent.example.com",
    pathname: "/sessions/t-1", search: "?x=1", href: "https://agent.example.com/sessions/t-1?x=1&signin_error=not_allowed",
    assign: (url: string) => { visited.push(url); },
  };
  Object.assign(globalThis, {
    window: Object.assign(new EventTarget(), { isSecureContext: true }),
    location,
    history: { state: null, replaceState: (_state: unknown, _title: string, url: URL) => { replaced.push(url.href); } },
    sessionStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    fetch: async (path: string) => {
      if (path.endsWith("/providers/default")) {
        return Response.json({
          chat: "fake", pipeline: "none", managed: false, persistent: true, auth_required: true, authenticated: authed,
          sign_in_methods: [{ id: "oidc", label: "Example ID", url: "/auth/oidc/login" }],
        });
      }
      if (!authed) return Response.json({ detail: "Authentication required." }, { status: 401 });
      if (path.endsWith("/sessions")) {
        return Response.json({
          sessions: [{ id: "t-1", title: "Private", kind: "chat", status: "completed", runs: ["r-1"] }], ratings: {}, user: "alice",
        });
      }
      return Response.json({ providers: [] });
    },
  });
  let ui = defaults;
  const open = () => createPersonal("/api", () => {}, next => { ui = next; });
  const first = open();
  await wait(20);
  assert.equal(ui.auth?.error, "not_allowed");
  assert.deepEqual(replaced, ["https://agent.example.com/sessions/t-1?x=1"]);
  first.startSignIn(ui.auth!.methods![0]);
  assert.deepEqual(visited, ["/api/auth/oidc/login?return_to=%2Fsessions%2Ft-1%3Fx%3D1"]);
  first.close();

  // Text from the address is never shown.
  location.href = "https://agent.example.com/?signin_error=Call+this+number";
  const second = open();
  await wait(20);
  assert.equal(ui.auth?.error, "failed");
  second.close();

  authed = true;
  location.href = "https://agent.example.com/";
  const third = open();
  await wait(20);
  assert.equal(ui.sessions[0].title, "Private");
  authed = false;
  await third.syncSessions();
  assert.equal(ui.auth?.authenticated, false);
  assert.equal(ui.auth?.error, "session_ended");
  assert.equal(ui.auth?.methods?.length, 1);
  assert.equal(ui.sessions.length, 0);
  third.close();
});

test("observability grid helpers filter rows, total metrics and lay out a trace waterfall", async () => {
  const { filterRows, formatLatency, overviewTotals, related, waterfall } = await import("./observability");
  const usage = { calls: 1, input_tokens: 10, output_tokens: 5, total_tokens: 15, characters: 0 };
  const span = (id: string, parent: string | null, started_at: number, duration_ms: number, type: "span" | "generation" | "tool" = "span") =>
    ({ id, trace: "t1", session: "s1", name: id, parent, type, started_at, duration_ms, failed: false, model: null, input_tokens: null, output_tokens: null });
  const data = {
    sessions: [{ id: "s1", title: "Count words", kind: "chat" as const, status: "completed" as const, traces: 1,
      started_at: 1, updated_at: 2, latency_ms: 1000, errors: 0, usage, models: ["FakeLLM"] }],
    traces: [
      { id: "t1", session: "s1", kind: "chat" as const, name: "Count words", status: "completed" as const, model: "FakeLLM",
        provider: "fake", started_at: 1, latency_ms: 1000, spans: 3, errors: 0, usage, rating: 1 as const },
      { id: "t2", session: "s2", kind: "chat" as const, name: "Review", status: "failed" as const, model: null,
        provider: null, started_at: 3, latency_ms: 3000, spans: 0, errors: 1, usage, rating: 0 as const },
    ],
    spans: [span("child", "root", 1.5, 500, "generation"), span("root", null, 1, 1000)],
  };
  assert.deepEqual(filterRows(data.traces, "fakellm count").map(row => row.id), ["t1"]);
  assert.deepEqual(filterRows(data.sessions, "").length, 1);
  const totals = overviewTotals(data);
  assert.equal(totals.tokens, 30);
  assert.equal(totals.avgLatency, 2000);
  assert.equal(totals.errors, 1);
  assert.equal(totals.positive, 50);
  const bars = waterfall(data.spans);
  assert.deepEqual(bars.map(bar => [bar.id, bar.depth, Math.round(bar.offset), Math.round(bar.width)]), [["root", 0, 0, 100], ["child", 1, 50, 50]]);
  const picked = related(data, { tab: "sessions", id: "s1" });
  assert.equal(picked?.tab === "sessions" && picked.traces.length, 1);
  assert.equal(formatLatency(0.2), "<1 ms");
  assert.equal(formatLatency(2500), "2.50 s");
});

test("prompt input reads text attachments and reports its submit status", async () => {
  const note = new File(["Deploy on Friday."], "notes.md", { type: "text/markdown" });
  const binary = new File([new Uint8Array([0x89, 0x50, 0x00, 0x47])], "image.png", { type: "image/png" });
  const { files, rejected } = await readAttachments([note, binary]);
  assert.deepEqual(files.map(file => file.name), ["notes.md"]);
  assert.deepEqual(rejected, ["image.png"]);
  assert.equal(attachmentPrompt("  Summarize this  ", files),
    'Summarize this\n\n<attachment name="notes.md">\nDeploy on Friday.\n</attachment>');
  assert.equal(attachmentPrompt("Hi", []), "Hi");
  assert.deepEqual(promptParts(attachmentPrompt("Summarize this", files)), { text: "Summarize this", files: ["notes.md"] });
  assert.deepEqual(promptParts(attachmentPrompt("", files)), { text: "notes.md", files: ["notes.md"] });
  assert.equal(submitStatus(false, false), "ready");
  assert.equal(submitStatus(true, true), "submitted");
  assert.equal(submitStatus(false, true), "streaming");
});

function managed(catalog: object, options: { authed?: boolean; run?: object } = {}) {
  const f = fixture({ managed: true, remote: true });
  const sent: Array<Record<string, string>> = [];
  let authed = options.authed ?? true;
  globalThis.fetch = (async (path: string, init: RequestInit = {}) => {
    f.paths.push(path);
    if (path.endsWith("/default")) return Response.json({
      chat: "server", pipeline: "server", managed: true, persistent: true, auth_required: true, authenticated: authed,
      sign_in_methods: [{ id: "token" }],
    });
    if (path.endsWith("/auth/session")) { authed = true; return Response.json({ authenticated: true, user: "owner" }); }
    if (path.endsWith("/auth/logout")) { authed = false; return Response.json({ ok: true }); }
    if (path.endsWith("/sessions")) return Response.json({ sessions: [], ratings: {}, stats: undefined });
    if (path.endsWith("/catalog")) return Response.json(catalog);
    if (path.endsWith("/runs")) { sent.push(init.headers as Record<string, string>); return Response.json({ detail: "stop" }, { status: 503 }); }
    return Response.json({});
  }) as typeof fetch;
  return { ...f, sent };
}
const litellm = {
  id: "litellm", type: "litellm", name: "LiteLLM Proxy", runtimes: ["remote"], discovery: "ok",
  models: [{ id: "google/gemma-4-31b-it", label: "google/gemma-4-31b-it" }, { id: "team/manual", label: "team/manual", sources: ["static"] }],
};
const localFake = { id: "fake", type: "fake", name: "FakeLLM", runtimes: ["local"], models: [{ id: "pattern", label: "pattern" }] };

test("a managed server offers the models that it can run and sends the chosen one", async () => {
  const f = managed({ providers: [localFake, litellm], default: { provider: "litellm", model: "google/gemma-4-31b-it" } });
  const api = f.open();
  await wait(5);
  assert.deepEqual(f.state().models.map(m => `${m.provider}:${m.id}`),
    ["server:", "litellm:google/gemma-4-31b-it", "litellm:team/manual"]);
  assert.equal(f.state().model.provider, "server");
  assert.deepEqual(f.state().serverProviders,
    [{ id: "litellm", name: "LiteLLM Proxy", mark: "server", models: 2, discovery: "ok", added: ["team/manual"], customized: false }]);
  assert.equal(api.choose(f.state().models[2]), true);
  assert.equal(inference(f.state(), "chat"), "live");
  await api.start("chat", "hello");
  assert.equal(f.sent[0]["X-Agent-Provider"], "litellm");
  assert.equal(f.sent[0]["X-Agent-Model"], "team/manual");
  assert.equal(f.sent[0]["X-Agent-Key"], undefined);
  api.close();
});

test("without a server default the first listed model is chosen", async () => {
  const f = managed({ providers: [{ ...litellm, id: "litellm@remote" }], default: null });
  const api = f.open();
  await wait(5);
  assert.equal(f.state().models.some(m => m.provider === "server"), false);
  assert.deepEqual([f.state().model.provider, f.state().model.id], ["litellm", "google/gemma-4-31b-it"]);
  api.close();
});

test("a user changes discovery on a managed server and sees the new list", async () => {
  const f = managed({ providers: [litellm], default: null });
  const api = f.open();
  await wait(5);
  const catalog = globalThis.fetch;
  const changes: object[] = [];
  let failure: object | undefined;
  globalThis.fetch = (async (path: string, init: RequestInit = {}) => {
    if (path.includes("/providers/settings/")) {
      changes.push([path, init.method, JSON.parse(String(init.body))]);
      return failure ? Response.json(failure, { status: 422 }) : Response.json({});
    }
    if (path.endsWith("/catalog")) return Response.json({
      providers: [{ ...litellm, discovery: "off", customized: true, models: litellm.models.slice(1) }], default: null });
    return catalog(path, init);
  }) as typeof fetch;
  const before = { discovery_enabled: true, models: ["team/manual"] };
  assert.deepEqual(discoveryChange(before, true, " team/manual \n"), {});
  assert.deepEqual(discoveryChange(before, true, "a/b, c\na/b"), { models: ["a/b", "c"] });
  assert.deepEqual(await api.saveDiscovery("litellm", discoveryChange(before, false, "team/manual")), { ok: true });
  assert.deepEqual(changes, [["/api/providers/settings/litellm", "PATCH", { discovery_enabled: false }]]);
  assert.deepEqual(f.state().models.map(m => m.id), ["team/manual"]);
  assert.equal(f.state().model.id, "team/manual");
  assert.equal(f.state().serverProviders?.[0].customized, true);
  failure = { detail: [{ msg: "Value error, Invalid model ID: a b" }] };
  assert.deepEqual(await api.saveDiscovery("litellm", { models: ["a b"] }), { ok: false, error: "Invalid model ID: a b" });
  api.close();
});

test("a server without a model list keeps its default", async () => {
  for (const catalog of [{ providers: [] }, { providers: [{ ...litellm, models: [], discovery: "failed" }], default: null }]) {
    const f = managed(catalog);
    const api = f.open();
    await wait(5);
    assert.deepEqual(f.state().models.map(m => m.provider), ["server"]);
    assert.equal(f.state().model.provider, "server");
    api.close();
  }
});

test("server models load after sign-in and leave with the account", async () => {
  const f = managed({ providers: [litellm], default: null }, { authed: false });
  const api = f.open();
  await wait(5);
  assert.equal(f.paths.some(p => p.endsWith("/catalog")), false);
  assert.equal(await api.signIn("test-token"), true);
  await wait(5);
  assert.equal(f.state().model.provider, "litellm");
  await api.signOut();
  assert.deepEqual(f.state().models.map(m => m.provider), ["server"]);
  assert.equal(f.state().model.provider, "server");
  assert.equal(f.state().serverProviders, undefined);
  api.close();
});

test("a model from a gateway without an icon falls back to the server mark", () => {
  assert.equal(providerMark({ provider: "litellm" }), "server");
  assert.equal(providerMark({ provider: "nim" }), "nim");
});

const page = (hostname: string, protocol = "https:") => ({ hostname, protocol, origin: `${protocol}//${hostname}` });

test("the access token form is only offered at a local address, or when nothing else signs in", () => {
  const all = [{ id: "oidc", label: "SSO", url: "/auth/oidc/login" }, { id: "token" }, { id: "guest" }];
  const ids = (methods: typeof all | Array<{ id: string }>) => visibleMethods(methods).map(method => method.id);
  for (const [hostname, protocol] of [["localhost", "http:"], ["127.0.0.1", "http:"], ["[::1]", "http:"], ["app.localhost", "http:"], ["192.168.0.5", "http:"]]) {
    Object.assign(globalThis, { location: page(hostname, protocol) });
    assert.deepEqual(ids(all), ["oidc", "token", "guest"], hostname);
  }
  for (const hostname of ["agent.example.com", "localhost.example.com", "127.0.0.1.example.com"]) {
    Object.assign(globalThis, { location: page(hostname) });
    assert.deepEqual(ids(all), ["oidc", "guest"], hostname);
    assert.deepEqual(ids([{ id: "token" }, { id: "guest" }]), ["token", "guest"], hostname);
  }
});

test("a guest keeps nothing in the browser and returns to the sign-in page when the guest view ends", async () => {
  let guest = false;
  let reloads = 0;
  const stored = new Map([["agent:personal:v1", JSON.stringify({ sessions: [{ id: "old", title: "Private", runs: [] }], locale: "ko" })],
    ["workbench.gallery.live-chat.v1.archive", JSON.stringify([{ id: "mine", label: "Mine", snapshot: 1 }])]]);
  const paths: string[] = [];
  Object.assign(globalThis, {
    window: Object.assign(new EventTarget(), { isSecureContext: true }),
    location: { ...page("agent.example.com"), href: "https://agent.example.com/", reload: () => { reloads++; } },
    localStorage: { getItem: (key: string) => stored.get(key) ?? null, setItem: (key: string, value: string) => stored.set(key, value) },
    sessionStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    fetch: async (path: string) => {
      paths.push(path);
      if (path.endsWith("/providers/default")) {
        return Response.json(guest
          ? { chat: "fake", pipeline: "none", managed: false, persistent: false, auth_required: false, authenticated: true, guest: true, sign_in_methods: [] }
          : { chat: "server", pipeline: "server", managed: true, persistent: true, auth_required: true, authenticated: false,
            sign_in_methods: [{ id: "oidc", url: "/auth/oidc/login" }, { id: "token" }, { id: "guest" }] });
      }
      if (path.endsWith("/auth/guest")) { guest = true; return Response.json({ authenticated: true, guest: true }); }
      return Response.json({ detail: "Authentication required." }, { status: 401 });
    },
  });
  let ui = defaults;
  const open = () => createPersonal("/api", () => {}, next => { ui = next; });
  const signIn = open();
  await wait(20);
  assert.deepEqual(ui.auth?.methods?.map(method => method.id), ["oidc", "guest"]);
  await signIn.enterGuest();
  assert.equal(reloads, 1);
  signIn.close();

  paths.length = 0;
  const api = open();
  await wait(20);
  assert.equal(ui.loaded && ui.auth?.guest, true);
  assert.deepEqual(ui.models.map(model => model.provider), ["fake", "none"]);
  assert.deepEqual(ui.sessions, []);
  assert.deepEqual(paths, ["/api/providers/default"]);
  assert.equal(stored.get("agent:personal:v1"), JSON.stringify({ locale: "ko" }));
  const archive = galleryArchive<number>("workbench.gallery.live-chat.v1");
  assert.deepEqual(archive.list(), []);
  archive.archive("guest-run", 2);
  assert.equal(archive.restore("guest-run"), 2);
  assert.doesNotMatch(JSON.stringify([...stored]), /guest-run/);

  // The guest cookie ran out.
  assert.ok(!await api.start("chat", "hello"));
  await wait(20);
  assert.equal(reloads, 2);
  api.close();
  keepRecordingsInMemory(false);
  assert.deepEqual(archive.list().map(item => item.id), ["mine"]);
});

test("a run on the default model shows the model that answered", () => {
  const metrics = { input_tokens: 10, output_tokens: 5, total_tokens: 15, calls: 1, tool_calls: 0, model: "served" };
  const run = { provider: null, model_label: null, metrics, effort: null, tools: [], checkpoint_id: null };
  assert.equal(runModelMeta(run), "served · 15 tok");
  assert.equal(runMetaDetails(run).model, "served");
  assert.equal(runMetaDetails({ ...run, model_label: "picked" }).model, "picked");
});
