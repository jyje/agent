import { test } from "node:test";
import assert from "node:assert/strict";
import { setTimeout as wait } from "node:timers/promises";
import { createPersonal, defaults, reconnectNotice, spanTree } from "./personal";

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
    f.tab.set("orbit:codex-model:v1", "model1");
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
    f.tab.set("orbit:codex-model:v1", "model1");
    const api = f.open();
    await wait(0);
    assert.deepEqual(f.paths, ["/api/providers/default"]);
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

test("private HTTP requires explicit tab consent and uses only temporary device grants", async () => {
  const f = fixture();
  Object.assign(window, { isSecureContext: false });
  Object.assign(location, { protocol: "http:", hostname: "10.0.10.13", origin: "http://10.0.10.13:1420" });
  const api = f.open();
  assert.equal(api.localDevices, false);
  await api.connect("codex");
  assert.deepEqual(f.paths, ["/api/providers/default"]);
  api.setPrivateAccess(true);
  await api.connect("codex");
  assert.equal(f.paths.at(-1), "/api/providers/codex/device");
  api.close();
  const reloaded = f.open();
  assert.equal(f.state().trustPrivateHttp, true);
  reloaded.setPrivateAccess(false);
  assert.equal(f.tab.size, 0);
  reloaded.close();
  Object.assign(location, { hostname: "172.32.0.1", origin: "http://172.32.0.1" });
  const publicApp = f.open();
  publicApp.setPrivateAccess(true);
  assert.equal(publicApp.privateOrigin, "");
  assert.equal(f.tab.size, 0);
  publicApp.close();
});
