import type { Overview } from "./observability";
import { privateHttpOrigin, canEnterKey, createWorkbench, isTerminal, type Kind, type ModelChoice, type Run, type WorkbenchState } from "./index";

export const external = ["openai", "anthropic", "codex", "nim", "copilot"] as const;
export type External = typeof external[number];
export const names = { openai: "OpenAI", anthropic: "Anthropic", codex: "Codex", nim: "NVIDIA NIM", copilot: "GitHub Copilot",
  fake: "FakeLLM", none: "No LLM", server: "Server default" };
export type Model = { provider: ModelChoice; id: string; label: string };
type Connection = { enabled: boolean; busy?: boolean; error?: string; code?: string; url?: string };
export type Session = { id: string; title: string; runs: string[]; kind?: Kind; status?: Run["status"] };
export type Rating = { value: number; sync: "local" | "sent" | "retry" };
export type UsageSummary = {
  calls: number; input_tokens: number; output_tokens: number; total_tokens: number; characters?: number;
};
export type WorkspaceStats = {
  runs: number; waiting: number; calls: number; input_tokens: number; output_tokens: number;
  total_tokens: number; helpful: number; unhelpful: number;
};
export type AuthStatus = {
  required: boolean; authenticated: boolean; user?: string | null; busy?: boolean; error?: string;
};
export type Span = {
  id: string; name: string; parent?: string; duration_ms: number; failed: boolean;
  inference?: { model: string; provider: string; input_tokens?: number; output_tokens?: number; characters?: number; tools: string[] };
};
export type Observation = {
  session: string; trace: string; spans: Span[]; usage?: UsageSummary; rating?: Rating | null;
};

export function spanTree(trace?: Observation) {
  const spans = trace?.spans || [];
  const children = new Map<string | undefined, Span[]>();
  const ids = new Set(spans.map(s => s.id));
  for (const span of spans) {
    const key = span.parent && ids.has(span.parent) ? span.parent : undefined;
    if (!children.has(key)) children.set(key, []);
    children.get(key)!.push(span);
  }
  function visit(parent?: string, depth = 0): Array<Span & { depth: number }> {
    return (children.get(parent) ?? []).flatMap(span => [
      { ...span, depth }, ...visit(span.id, depth + 1),
    ]);
  }
  return visit();
}

export function traceUsage(trace?: Observation): UsageSummary {
  if (trace?.usage) return trace.usage;
  let calls = 0, input_tokens = 0, output_tokens = 0, characters = 0;
  for (const span of trace?.spans || []) {
    if (span.inference) {
      calls++;
      input_tokens += span.inference.input_tokens ?? 0;
      output_tokens += span.inference.output_tokens ?? 0;
      characters += span.inference.characters ?? 0;
    }
  }
  return { calls, input_tokens, output_tokens, total_tokens: input_tokens + output_tokens, characters };
}

export async function copyDeviceCode(code: string, feedback: (copied: boolean | undefined) => void) {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(code);
    else {
      // Some mobile browsers only expose the clipboard API on secure origins.
      const input = document.createElement("textarea");
      input.value = code;
      input.readOnly = true;
      input.style.cssText = "position:fixed;opacity:0;inset:0;pointer-events:none";
      const button = document.activeElement as HTMLElement | null;
      (button?.closest('[role="dialog"]') ?? document.body).append(input);
      try {
        input.select();
        if (!document.execCommand("copy")) throw new Error("Manual copy required");
      } finally {
        input.remove();
        button?.focus({ preventScroll: true });
      }
    }
    feedback(true);
  } catch {
    feedback(false);
  }
  setTimeout(() => feedback(undefined), 2200);
}

export interface PersonalState {
  trustPrivateHttp?: boolean;
  model: Model;
  models: Model[];
  connections: Partial<Record<External, Connection>>;
  sessions: Session[];
  ratings: Record<string, Rating>;
  observations: Record<string, Observation>;
  stats?: WorkspaceStats;
  auth?: AuthStatus;
  locale: "en" | "ko";
  // Reasoning effort for the selected model. Empty means the model's default.
  effort?: string;
  efforts?: string[];
  server?: Record<Kind, "fake" | "live" | "none" | "server"> & {
    managed: boolean; persistent?: boolean; auth_required?: boolean; authenticated?: boolean; user?: string | null;
  };
  reconnect?: Model;
  pending?: string;
  error?: string;
  traceError?: string;
}
const fake: Model = { provider: "fake", id: "", label: names.fake };
const fixed: Model[] = [fake, { provider: "none", id: "", label: names.none }, { provider: "server", id: "", label: names.server }];
export const defaults: PersonalState = { model: fake, models: fixed, connections: {}, sessions: [], ratings: {}, observations: {}, locale: "en" };
const storageKey = "orbit:personal:v1";
const codexSelection = "orbit:codex-model:v1";
const activeSession = "orbit:active-session:v1";

export function authLocked(ui: PersonalState) {
  return !!ui.auth?.required && !ui.auth.authenticated;
}

export function workspaceSummary(ui: PersonalState) {
  const scores = Object.values(ui.ratings);
  const helpful = ui.stats ? ui.stats.helpful : scores.filter(r => r.value).length;
  const unhelpful = ui.stats ? ui.stats.unhelpful : scores.filter(r => !r.value).length;
  const rated = helpful + unhelpful;
  const approvalRate = rated > 0 ? Math.round((helpful / rated) * 100) : undefined;
  return {
    helpful,
    unhelpful,
    approvalRate,
    calls: ui.stats?.calls ?? 0,
    input_tokens: ui.stats?.input_tokens ?? 0,
    output_tokens: ui.stats?.output_tokens ?? 0,
    total_tokens: ui.stats?.total_tokens ?? 0,
    waiting: ui.stats?.waiting ?? ui.sessions.filter(s => s.status === "waiting").length,
    runs: ui.stats?.runs ?? 0,
  };
}

export function reconnecting(ui: PersonalState) {
  return !!ui.reconnect && !!ui.connections[ui.reconnect.provider as External]?.busy;
}

export function reconnectNotice(ui: PersonalState, t: { unavailable: string; reconnectModel: string; authRequired?: string }) {
  if (authLocked(ui)) return t.authRequired || "Sign in with an access token in Settings to continue.";
  if (!ui.reconnect || reconnecting(ui)) return "";
  return ui.models.some(m => m.provider === ui.reconnect?.provider) ? t.unavailable : t.reconnectModel;
}

export function inference(ui: PersonalState, kind: Kind) {
  return ui.model.provider === "server" ? ui.server?.[kind] || "server" : ui.model.provider;
}

export function choices(state: PersonalState, kind: Kind, search: string) {
  return state.models.filter(m => (m.provider !== "none" || kind === "pipeline") &&
    [names[m.provider], m.id, m.label].join(" ").toLowerCase().includes(search.trim().toLowerCase()));
}

export function createPersonal(base: string, onRun: (state: WorkbenchState) => void,
  onChange: (state: PersonalState) => void, token?: string) {
  let ui = { ...defaults };
  let current: Run | undefined;
  let lastStatus: Run["status"] | undefined;
  let closed = false;
  const localDevices = token ? base : ["http://localhost:1420", "http://127.0.0.1:1420",
    "http://localhost:3000", "http://127.0.0.1:3000"].includes(location.origin) ? "http://127.0.0.1:8000" : "";
  const keys = new Map<ModelChoice, string>();
  const attempts = new Map<External, number>();
  const persistLocal = () => {
    const payload = ui.server?.persistent || ui.auth?.required
      ? { locale: ui.locale }
      : { sessions: ui.sessions, ratings: ui.ratings, locale: ui.locale };
    try { localStorage.setItem(storageKey, JSON.stringify(payload)); } catch {}
  };
  const update = (changes: Partial<PersonalState>) => {
    if (closed) return;
    ui = { ...ui, ...changes };
    onChange(ui);
    if (changes.sessions || changes.ratings || changes.locale || changes.server || changes.auth) {
      persistLocal();
    }
  };
  try {
    const { sessions = [], ratings = {}, locale } = JSON.parse(localStorage.getItem(storageKey) || "{}");
    ui = { ...ui, sessions, ratings, locale: locale === "ko" ? "ko" : "en" };
  } catch {}
  // Private network addresses are always trusted. Device grants still stay in this tab's memory.
  const privateOrigin = privateHttpOrigin();
  if (privateOrigin) ui.trustPrivateHttp = true;
  // Remember only the chosen model ID for this tab. Never persist a grant or API key.
  if (localDevices && canEnterKey()) {
    try {
      const id = sessionStorage.getItem(codexSelection);
      if (id) {
        const model: Model = { provider: "codex", id, label: id };
        ui = { ...ui, model, reconnect: model, connections: { codex: { enabled: true, busy: true } } };
      }
    } catch {}
  }
  onChange(ui);

  async function request<T>(path: string, body?: object, key?: string, local = false): Promise<T> {
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = "Bearer " + token;
    if (key) headers["X-Orbit-Key"] = key;
    if (body) headers["Content-Type"] = "application/json";
    if (local) headers["X-Orbit-Local"] = "1";
    const response = await fetch((local ? localDevices : base) + path, { headers, method: body ? "POST" : "GET",
      credentials: local ? "omit" : "same-origin",
      keepalive: path === "/providers/device/disconnect",
      redirect: "error", cache: "no-store", body: body ? JSON.stringify(body) : undefined });
    if (!response.ok) {
      const detail = (await response.json().catch(() => ({}))).detail;
      throw new Error(typeof detail === "string" ? detail : "HTTP " + response.status);
    }
    return response.json();
  }

  async function syncSessions(restoreActive = false) {
    if (!ui.server?.persistent || authLocked(ui)) return;
    try {
      const data = await request<{
        sessions: Session[]; ratings: Record<string, Rating>; stats: WorkspaceStats; user?: string | null;
      }>("/sessions");
      if (closed) return;
      update({
        sessions: data.sessions,
        ratings: data.ratings,
        stats: data.stats,
        auth: ui.auth ? { ...ui.auth, authenticated: true, user: data.user ?? ui.auth.user } : undefined,
      });
      if (restoreActive && !current) {
        let savedSession: string | null | undefined;
        try { savedSession = sessionStorage.getItem(activeSession); } catch {}
        if (savedSession && data.sessions.some(s => s.id === savedSession)) {
          void open(savedSession);
        }
      }
    } catch {}
  }

  const client = createWorkbench(base, state => {
    const r = state.run;
    if (r) {
      const old = ui.sessions.find(s => s.id === r.thread_id);
      const runs = [...new Set([...(old?.runs || []), r.id])];
      const entry: Session = {
        id: r.thread_id, title: old?.title || r.prompt.slice(0, 64), runs, kind: r.kind, status: r.status,
      };
      if (current?.id !== r.id || old?.status !== r.status) {
        update({ sessions: [entry, ...ui.sessions.filter(s => s.id !== r.thread_id)].slice(0, 100) });
      }
      if (ui.server?.persistent) {
        try { sessionStorage.setItem(activeSession, r.thread_id); } catch {}
        if ((current?.id !== r.id || lastStatus !== r.status) && (r.status === "waiting" || isTerminal(r.status))) {
          void syncSessions(false);
        }
      }
    }
    current = r;
    lastStatus = r?.status;
    onRun(state);
  }, token, "fake");

  const restoreSelection = ui.reconnect;
  void request<NonNullable<PersonalState["server"]>>("/providers/default").then(server => {
    if (closed) return;
    const auth: AuthStatus = {
      required: !!server.auth_required,
      authenticated: server.authenticated !== false,
      user: server.user,
    };
    if (server.managed) {
      const model = fixed.find(m => m.provider === "server")!;
      update({ server, auth, models: [model], connections: {} });
      choose(model);
      if (server.persistent && auth.authenticated) void syncSessions(true);
    } else {
      update({
        server,
        auth,
        ...(auth.required && !auth.authenticated ? { sessions: [], ratings: {}, stats: undefined } : {}),
      });
      if (server.persistent && auth.authenticated) void syncSessions(true);
      if (restoreSelection && !attempts.has("codex")) {
        if (!auth.authenticated) connection("codex", { enabled: false });
        else if (ui.reconnect?.provider === "codex") void connect("codex", "", true);
        else connection("codex", { enabled: false });
      }
    }
  }).catch(() => {
    if (restoreSelection && !attempts.has("codex")) connection("codex", { enabled: false });
  });

  function choose(model: Model) {
    const same = current && (current.provider || "server") === model.provider &&
      (!model.id || current.model_label === model.id);
    if (!same && current && !isTerminal(current.status)) return false;
    if (!same && current) {
      client.reset();
      if (ui.server?.persistent) {
        try { sessionStorage.removeItem(activeSession); } catch {}
      }
    }
    client.configure(model.provider, keys.get(model.provider) || "", model.id);
    void loadEfforts(model);
    if (localDevices) {
      try {
        if (model.provider === "codex") sessionStorage.setItem(codexSelection, model.id);
        else sessionStorage.removeItem(codexSelection);
      } catch {}
    }
    update({ model, error: "", reconnect: undefined, effort: "", efforts: [] });
    return true;
  }

  async function loadEfforts(model: Model) {
    if (!["openai", "anthropic"].includes(model.provider) || !model.id) return;
    const query = "?model=" + encodeURIComponent(model.id);
    const levels = await request<{ levels: string[] }>(`/providers/${model.provider}/efforts${query}`)
      .then(data => data.levels, () => []);
    if (closed || ui.model.provider !== model.provider || ui.model.id !== model.id) return;
    update({ efforts: levels });
  }

  function setEffort(level: string) {
    if (level && !ui.efforts?.includes(level)) return;
    client.setEffort(level);
    update({ effort: level });
  }

  function connection(provider: External, value: Connection) {
    update({ connections: { ...ui.connections, [provider]: value } });
  }
  function disconnect(provider: External) {
    attempts.set(provider, (attempts.get(provider) || 0) + 1);
    const key = keys.get(provider);
    if (key && (provider === "copilot" || provider === "codex"))
      void request("/providers/device/disconnect", {}, key).catch(() => {});
    keys.delete(provider);
  }
  function drop(provider: External) {
    disconnect(provider);
    if (ui.model.provider === provider && !ui.reconnect) choose(fake);
    update({ models: ui.models.filter(m => m.provider !== provider) });
    connection(provider, { enabled: false });
  }

  async function connect(provider: External, key = "", restore = false) {
    if (!canEnterKey(ui.trustPrivateHttp) || authLocked(ui)) return;
    drop(provider);
    const attempt = attempts.get(provider);
    const stale = () => closed || attempts.get(provider) !== attempt;
    connection(provider, { enabled: true, busy: true });
    try {
      let catalog: Record<string, string>;
      if (provider === "codex" || provider === "copilot") {
        const device = await request<{handle: string; code?: string; url?: string; available?: boolean}>(
          "/providers/" + provider + "/device" + (restore ? "?restore=true" : ""), {}, undefined, !!localDevices);
        if (device.available === false) {
          if (!stale()) connection(provider, { enabled: true });
          return;
        }
        if (stale()) { void request("/providers/device/disconnect", {}, device.handle).catch(() => {}); return; }
        key = device.handle;
        keys.set(provider, key);
        connection(provider, { enabled: true, busy: true, code: device.code, url: device.url });
        do {
          await new Promise(resolve => setTimeout(resolve, restore ? 500 : 2500));
          if (stale()) return;
          catalog = await request("/providers/device/status", {}, key);
        } while (!Object.keys(catalog).length);
      } else {
        key = key.trim();
        catalog = await request("/providers/" + provider + "/models", {}, key);
      }
      if (stale()) return;
      const models = Object.entries(catalog).map(([id, label]) => ({ provider, id, label }));
      if (!models.length) throw new Error("No chat models available");
      keys.set(provider, key);
      update({ models: [...ui.models, ...models] });
      connection(provider, { enabled: true });
      const original = models.find(m => m.provider === ui.reconnect?.provider && m.id === ui.reconnect.id);
      if (original) choose(original);
    } catch (err) {
      if (!stale()) connection(provider, { enabled: true, error: String(err) });
    }
  }

  let inspection = 0;
  async function inspect(run: Pick<Run, "id">) {
    const sequence = ++inspection;
    try {
      const data = await request<Observation>("/runs/" + run.id + "/observability");
      if (sequence === inspection) {
        update({
          observations: { ...ui.observations, [run.id]: data },
          ...(data.rating ? { ratings: { ...ui.ratings, [run.id]: data.rating } } : {}),
          traceError: "",
        });
      }
    } catch (err) { if (sequence === inspection) update({ traceError: String(err) }); }
  }

  // Only the visible running trace needs polling. SSE status changes trigger a final read.
  function followTrace(id: string, status: Run["status"]) {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function read() {
      await inspect({ id });
      if (!stopped && !closed && status === "running") timer = setTimeout(read, 1000);
    }
    void read();
    return () => {
      stopped = true;
      clearTimeout(timer);
      inspection++;
    };
  }

  async function open(id: string) {
    if (authLocked(ui)) return false;
    const session = ui.sessions.find(s => s.id === id);
    const ids = session?.runs || [id];
    const loaded = await client.load(ids[ids.length - 1], ids.slice(0, -1));
    if (loaded && current) {
      if (ui.server?.persistent) {
        try { sessionStorage.setItem(activeSession, current.thread_id); } catch {}
      }
      const model = ui.models.find(m => m.provider === (current?.provider || "server") &&
        (!m.id || m.id === current?.model_label));
      if (model) choose(model);
      else {
        const provider = current.provider as ModelChoice;
        const id = current.model_label || "";
        client.configure(provider, "", id);
        const reconnect = { provider, id, label: id };
        update({ model: reconnect, reconnect });
      }
    }
    return loaded;
  }

  async function signIn(accessToken: string) {
    const trimmed = accessToken.trim();
    if (!trimmed) return false;
    update({ auth: { required: !!ui.auth?.required, authenticated: !!ui.auth?.authenticated, user: ui.auth?.user, busy: true, error: "" } });
    try {
      const res = await request<{ authenticated: boolean; user?: string | null }>("/auth/session", { token: trimmed });
      update({ auth: { required: true, authenticated: res.authenticated, user: res.user }, error: "" });
      await syncSessions(true);
      return true;
    } catch (err) {
      update({ auth: { required: true, authenticated: false, user: null, error: err instanceof Error ? err.message : String(err) } });
      return false;
    }
  }

  async function signOut() {
    for (const provider of external) drop(provider);
    await request("/auth/logout", {}).catch(() => {});
    client.reset();
    try { sessionStorage.removeItem(activeSession); } catch {}
    const required = !!ui.auth?.required;
    update({
      sessions: [],
      ratings: {},
      observations: {},
      stats: undefined,
      error: "",
      traceError: "",
      auth: { required, authenticated: !required, user: null },
    });
    if (!required && ui.server?.persistent) await syncSessions(false);
  }

  function release(event: PageTransitionEvent) {
    // A running task may still need its CLI process after navigation.
    if (event.persisted) return;
    for (const provider of ["codex", "copilot"] as const) {
      if (keys.has(provider) && !(current?.status === "running" && current.provider === provider)) disconnect(provider);
    }
  }
  window.addEventListener("pagehide", release);
  return {
    ...client, choose, setEffort, connect, inspect, followTrace, open, signIn, signOut, syncSessions,
    overview: () => request<Overview>("/observability"),
    runDetail: (id: string) => request<Run>("/runs/" + id),
    privateOrigin, localDevices: !!localDevices,
    reset() {
      client.reset();
      if (ui.server?.persistent) {
        try { sessionStorage.removeItem(activeSession); } catch {}
      }
      if (ui.reconnect) choose(fake);
      update({ error: "" });
    },
    start(kind: Kind, prompt: string) {
      if (ui.reconnect || authLocked(ui)) return Promise.resolve(false);
      return client.start(kind, prompt);
    },
    decide(approved: boolean) {
      if (authLocked(ui) || (approved && ui.reconnect)) return Promise.resolve(false);
      return client.decide(approved);
    },
    setLocale(locale: PersonalState["locale"]) { update({ locale }); },
    toggle(provider: External, enabled: boolean) {
      if (authLocked(ui)) return;
      if (enabled && localDevices && (provider === "codex" || provider === "copilot")) {
        void connect(provider, "", true);
      } else if (enabled) connection(provider, { enabled });
      else {
        drop(provider);
        if (ui.reconnect?.provider === provider && !current) choose(fake);
        if (provider === "codex") {
          try { sessionStorage.removeItem(codexSelection); } catch {}
        }
      }
    },
    async rate(id: string, value: number) {
      if (ui.pending || authLocked(ui)) return;
      update({ pending: id, error: "" });
      try {
        const result = await request<Rating>("/runs/" + id + "/feedback", { value });
        update({ ratings: { ...ui.ratings, [id]: result } });
        if (ui.server?.persistent) void syncSessions(false);
      } catch (err) { update({ error: String(err) }); }
      finally { update({ pending: undefined }); }
    },
    close() {
      window.removeEventListener("pagehide", release);
      closed = true;
      for (const provider of external) disconnect(provider);
      client.close();
    },
  };
}

export type Personal = ReturnType<typeof createPersonal>;
