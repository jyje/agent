import { keepRecordingsInMemory } from "./gallery-recordings";
import type { Overview } from "./observability";
import { privateHttpOrigin, canEnterKey, createWorkbench, errorMessage, fetchApi, isTerminal, type Kind, type ModelChoice, type Run, type WorkbenchState } from "./index";

export const apiGroups = ["openai", "anthropic", "gemini"] as const;
export type ProviderType = typeof apiGroups[number];
export const standaloneProviders = ["codex", "nim", "copilot"] as const;
export type StandaloneProvider = typeof standaloneProviders[number];
export const external = ["openai", "anthropic", "gemini", "codex", "nim", "copilot"] as const;
export type External = typeof external[number];
export const names: Record<string, string> = {
  openai: "OpenAI API", anthropic: "Anthropic API", gemini: "Google AI API",
  codex: "OpenAI Codex", nim: "NVIDIA NIM API", copilot: "GitHub Copilot",
  openrouter: "OpenRouter", litellm: "LiteLLM Proxy",
  "openai-compatible": "OpenAI Compatible", "anthropic-compatible": "Anthropic Compatible",
  fake: "FakeLLM", none: "No LLM", server: "Server default",
};
export const defaultBaseUrls: Record<ProviderType, string> = {
  openai: "https://api.openai.com/v1",
  anthropic: "https://api.anthropic.com/v1",
  gemini: "https://generativelanguage.googleapis.com/v1beta/openai",
};
// What a user may change over the initial values. null goes back to them.
export type DiscoverySettings = { discovery_enabled: boolean; models: string[] };
export type DiscoveryChange = { [K in keyof DiscoverySettings]?: DiscoverySettings[K] | null };
export const discoveryReset: DiscoveryChange = { discovery_enabled: null, models: null };
// Send only what changed, so the other setting keeps following the initial value.
export function discoveryChange(before: DiscoverySettings, enabled: boolean, text: string): DiscoveryChange {
  const models = [...new Set(text.split(/[\s,]+/).filter(Boolean))];
  return {
    ...(enabled !== before.discovery_enabled ? { discovery_enabled: enabled } : {}),
    ...(models.join("\n") !== before.models.join("\n") ? { models } : {}),
  };
}
export type SavedProvider = DiscoverySettings & {
  customized: boolean;
  id: string;
  type: ProviderType;
  name: string;
  base_url: string;
  enabled: boolean;
  has_key: boolean;
};
export type Model = {
  provider: ModelChoice;
  id: string;
  label: string;
  providerType?: External | "fake" | "none" | "server";
  providerName?: string;
};
// A managed server lists its own providers. `models` counts what each one offers.
export type ServerProvider = {
  id: ModelChoice; name: string; mark: External | "server"; models: number; discovery: "ok" | "failed" | "off";
  added: string[]; customized: boolean;
};
type ServerCatalog = {
  providers: Array<{
    id: string; type: string; name: string; runtimes: string[]; discovery?: ServerProvider["discovery"];
    models: Array<{ id: string; label: string; sources?: string[] }>; customized?: boolean;
  }>;
  // null means that runs must name a model. Older servers leave it out.
  default?: { provider: string; model: string } | null;
};
export function providerMark(model: Pick<Model, "provider" | "providerType">): External | "fake" | "none" | "server" {
  if (model.providerType) return model.providerType;
  if (model.provider.startsWith("prov_")) return "openai";
  // Gateways such as LiteLLM have no icon of their own.
  return [...external, "fake", "none"].includes(model.provider) ? (model.provider as External | "fake" | "none") : "server";
}
export function providerLabel(model: Pick<Model, "provider" | "providerName">) {
  return model.providerName || names[model.provider] || model.provider;
}
export function runProviderMark(
  run: Pick<Run, "provider">,
  savedProviders: readonly SavedProvider[] = [],
): External | "" {
  const providerId = run.provider || "";
  if (!providerId) return "";
  const saved = savedProviders.find(item => item.id === providerId);
  if (saved) return saved.type;
  return (external as readonly string[]).includes(providerId) ? (providerId as External) : "";
}
export function formatTokens(count: number) {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M`;
  if (count >= 1_000) return `${(count / 1_000).toFixed(1)}k`;
  return count.toLocaleString();
}
export function runModelMeta(
  run: Pick<Run, "provider" | "model_label" | "metrics" | "effort">,
  savedProviders: readonly SavedProvider[] = [],
) {
  const providerId = run.provider || "";
  const saved = savedProviders.find(item => item.id === providerId);
  const hasIcon = !!runProviderMark(run, savedProviders);
  const providerName = saved?.name || (providerId ? names[providerId] : "");
  const model = run.model_label || run.metrics?.model || "";
  const head = hasIcon
    ? (model || providerName || "")
    : (providerName && model && providerName !== model
      ? `${providerName} · ${model}`
      : (model || providerName || ""));
  const parts = head ? [head] : [];
  const metrics = run.metrics;
  if (metrics?.latency_ms != null) {
    parts.push(metrics.latency_ms < 1000 ? `${Math.round(metrics.latency_ms)}ms` : `${(metrics.latency_ms / 1000).toFixed(1)}s`);
  }
  if (metrics?.tps != null) {
    parts.push(`${metrics.tps.toFixed(1)} tok/s`);
  }
  if (metrics?.total_tokens) {
    parts.push(`${formatTokens(metrics.total_tokens)} tok`);
  }
  return parts.join(" · ");
}

export function runMetaDetails(
  run: Pick<Run, "provider" | "model_label" | "metrics" | "effort" | "tools" | "checkpoint_id">,
  savedProviders: readonly SavedProvider[] = [],
) {
  const providerId = run.provider || "";
  const saved = savedProviders.find(item => item.id === providerId);
  const provider = saved?.name || (providerId ? names[providerId] : "") || undefined;
  const model = run.model_label || run.metrics?.model || undefined;
  const m = run.metrics;
  const fmtMs = (ms?: number | null) =>
    ms == null ? undefined : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;
  return {
    provider,
    model,
    effort: m?.effort || run.effort || undefined,
    latency: fmtMs(m?.latency_ms),
    ttft: fmtMs(m?.ttft_ms),
    tps: m?.tps != null ? `${m.tps.toFixed(1)} tok/s` : undefined,
    tokens: m?.total_tokens
      ? `${(m.input_tokens ?? 0).toLocaleString()} in / ${(m.output_tokens ?? 0).toLocaleString()} out (${m.total_tokens.toLocaleString()})`
      : undefined,
    calls: m && (m.calls || m.tool_calls)
      ? `${m.calls ?? 0} model · ${m.tool_calls ?? run.tools.length} tools`
      : undefined,
    checkpoint: run.checkpoint_id ? run.checkpoint_id.slice(-8) : undefined,
  };
}
type Connection = { enabled: boolean; busy?: boolean; error?: string; code?: string; url?: string };
export type Session = { id: string; title: string; runs: string[]; kind?: Kind; status?: Run["status"]; pinned?: boolean; forked_from?: string | null };
export type SessionMessage = {
  id?: string | null;
  role: string;
  content: unknown;
  reasoning?: string | null;
  name?: string | null;
  tool_calls?: Array<Record<string, unknown>> | null;
  tool_call_id?: string | null;
};
export type SessionToolExecution = {
  id?: string | null;
  name: string;
  arguments?: unknown;
  output?: unknown;
};
export type SessionState = {
  checkpoint_id?: string | null;
  messages: SessionMessage[];
  tools: SessionToolExecution[];
  todos: Run["todos"];
};
export type SessionDetail = {
  session: Session;
  runs: Run[];
  state: SessionState;
};
export type Rating = { value: number; sync: "local" | "sent" | "retry" };
export type UsageSummary = {
  calls: number; input_tokens: number; output_tokens: number; total_tokens: number; characters?: number;
};
export type WorkspaceStats = {
  runs: number; waiting: number; calls: number; input_tokens: number; output_tokens: number;
  total_tokens: number; helpful: number; unhelpful: number;
};
// The server lists its enabled methods. One with a url starts in the browser, "token" is a form and "guest" a button.
export type SignInMethod = { id: string; label?: string; url?: string };
export type AuthStatus = {
  required: boolean; authenticated: boolean; user?: string | null; busy?: boolean; error?: string;
  methods?: SignInMethod[];
  // Trying the app without an account. The server keeps nothing.
  guest?: boolean;
};
// Pasting an access token is for local use. Elsewhere it only shows when there is no other way to sign in.
export function visibleMethods(methods: SignInMethod[]) {
  const local = /^(localhost|.+\.localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname) || !!privateHttpOrigin();
  return local || !methods.some(method => method.url) ? methods : methods.filter(method => method.id !== "token");
}
export type RuntimeCapabilities = {
  profile: "local" | "cloud";
  allow_local_runtime: boolean;
  allow_remote_switch: boolean;
  can_switch_mode: boolean;
  local_bin_dir?: string | null;
};
export type RuntimeStatus = {
  mode: "local" | "remote";
  remote_url: string;
  has_remote_api_key: boolean;
  remote_connected?: boolean | null;
  remote_server?: string;
  remote_version?: string | null;
  remote_graphs?: string[];
  remote_latency_ms?: number | null;
  remote_error?: string | null;
  capabilities: RuntimeCapabilities;
};
export type RuntimeTestResult = {
  mode: "remote";
  connected: boolean;
  url: string;
  server?: string;
  version?: string | null;
  graphs?: string[];
  latency_ms?: number;
  provider_count?: number;
  error?: string;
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
  savedProviders: SavedProvider[];
  connections: Record<string, Connection | undefined>;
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
    managed: boolean; persistent?: boolean; auth_required?: boolean; authenticated?: boolean; user?: string | null; sign_in_methods?: SignInMethod[]; guest?: boolean;
    execution_mode?: "local" | "remote"; deployment_profile?: "local" | "cloud"; remote_connected?: boolean; remote_version?: string | null;
  };
  serverProviders?: ServerProvider[];
  runtime?: RuntimeStatus;
  reconnect?: Model;
  pending?: string;
  error?: string;
  traceError?: string;
  // The server has said who the user is, or could not be reached.
  loaded?: boolean;
}
const fake: Model = { provider: "fake", id: "", label: names.fake };
const serverDefault: Model = { provider: "server", id: "", label: names.server };
const guestModels: Model[] = [fake, { provider: "none", id: "", label: names.none }];
const fixed: Model[] = [...guestModels, serverDefault];
export const defaults: PersonalState = {
  model: fake, models: fixed, savedProviders: [], connections: {}, sessions: [], ratings: {}, observations: {}, locale: "en",
};
const storageKey = "agent:personal:v1";
const legacyStorageKey = "orbit:personal:v1";
const codexSelection = "agent:codex-model:v1";
const legacyCodexSelection = "orbit:codex-model:v1";
const activeSession = "agent:active-session:v1";
const legacyActiveSession = "orbit:active-session:v1";

function readMigratedStorage(storage: Storage, key: string, legacyKey: string): string | null {
  try {
    const current = storage.getItem(key);
    if (current !== null) return current;
    const legacy = storage.getItem(legacyKey);
    if (legacy !== null) {
      storage.setItem(key, legacy);
      storage.removeItem(legacyKey);
      return legacy;
    }
  } catch {}
  return null;
}

// No user data may load or show before the server says whether this browser has to sign in. An
// unreachable server never answers, so this stays true and the apps offer a retry instead.
export function authPending(ui: PersonalState) {
  return !ui.auth;
}

// The only request that leaves the browser before the sign-in state is known. It returns no user data.
const signInCheck = "/providers/default";

export function authLocked(ui: PersonalState) {
  return !!ui.auth?.required && !ui.auth.authenticated;
}

// A failed redirect sign-in returns to the app with the reason in the address. Read it once, and
// never show other text from the address.
const signInErrors = ["denied", "expired", "not_allowed"];
function takeSignInError() {
  try {
    const url = new URL(location.href);
    const reason = url.searchParams.get("signin_error");
    if (!reason) return "";
    url.searchParams.delete("signin_error");
    history.replaceState(history.state, "", url);
    return signInErrors.includes(reason) ? reason : "failed";
  } catch {
    return "";
  }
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
  if (!ui.reconnect) return false;
  if (ui.connections[ui.reconnect.provider]?.busy) return true;
  return ui.savedProviders.some(
    item => (item.id === ui.reconnect?.provider || item.type === ui.reconnect?.provider) && !!ui.connections[item.id]?.busy,
  );
}

export function reconnectNotice(ui: PersonalState, t: { unavailable: string; reconnectModel: string; authRequired?: string }) {
  if (authLocked(ui)) return t.authRequired || "Sign in to continue.";
  if (!ui.reconnect || reconnecting(ui)) return "";
  return ui.models.some(m => m.provider === ui.reconnect?.provider) ? t.unavailable : t.reconnectModel;
}

export function inference(ui: PersonalState, kind: Kind) {
  if (ui.model.provider === "server") return ui.server?.[kind] || "server";
  const mark = providerMark(ui.model);
  return mark === "server" ? "live" : mark;
}

export function choices(state: PersonalState, kind: Kind, search: string) {
  const needle = search.trim().toLowerCase();
  return state.models.filter(m => (m.provider !== "none" || kind === "pipeline") &&
    [providerLabel(m), names[providerMark(m)], m.id, m.label].join(" ").toLowerCase().includes(needle));
}

export type ModelChoiceGroup = {
  provider: ModelChoice;
  mark: External | "fake" | "none" | "server";
  label: string;
  models: Model[];
};

export function groupedChoices(state: PersonalState, kind: Kind, search: string): {
  standalone: Model[];
  groups: ModelChoiceGroup[];
} {
  const standalone: Model[] = [];
  const groups: ModelChoiceGroup[] = [];
  const byProvider = new Map<ModelChoice, ModelChoiceGroup>();
  for (const model of choices(state, kind, search)) {
    if (model.provider === "fake" || model.provider === "none" || model.provider === "server") {
      standalone.push(model);
      continue;
    }
    let group = byProvider.get(model.provider);
    if (!group) {
      group = {
        provider: model.provider,
        mark: providerMark(model),
        label: providerLabel(model),
        models: [],
      };
      byProvider.set(model.provider, group);
      groups.push(group);
    }
    group.models.push(model);
  }
  return { standalone, groups };
}

export function createPersonal(base: string, onRun: (state: WorkbenchState) => void,
  onChange: (state: PersonalState) => void, token?: string) {
  let ui = { ...defaults };
  let current: Run | undefined;
  let lastStatus: Run["status"] | undefined;
  let closed = false;
  let bootstrapped = false;
  let requestedSessionId = "";
  let resolveBootstrap!: () => void;
  const bootstrapReady = new Promise<void>(resolve => { resolveBootstrap = resolve; });
  // Resolves when the server has said who the user is, or when it is clear that it will not.
  let resolveAuth!: () => void;
  const authAnswered = new Promise<void>(resolve => { resolveAuth = resolve; });
  const barred = () => closed || authPending(ui) || authLocked(ui);
  const finishBootstrap = () => {
    resolveAuth();
    if (!bootstrapped) {
      bootstrapped = true;
      update({ loaded: true });
      resolveBootstrap();
    }
  };
  const privateOrigin = privateHttpOrigin();
  const localDevices = token ? base : ["http://localhost:1420", "http://127.0.0.1:1420",
    "http://localhost:3000", "http://127.0.0.1:3000"].includes(location.origin) ? "http://127.0.0.1:8000" : privateOrigin ? base : "";
  const keys = new Map<ModelChoice, string>();
  const attempts = new Map<string, number>();
  const persistLocal = () => {
    // Until then the saved sessions are still only in the browser, and this would erase them.
    if (authPending(ui)) return;
    const payload = ui.server?.persistent || ui.auth?.required || ui.auth?.guest
      ? { locale: ui.locale }
      : { sessions: ui.sessions, ratings: ui.ratings, locale: ui.locale };
    try { localStorage.setItem(storageKey, JSON.stringify(payload)); } catch {}
  };
  const update = (changes: Partial<PersonalState>) => {
    if (closed) return;
    ui = { ...ui, ...changes };
    if (changes.auth) resolveAuth();
    onChange(ui);
    if (changes.sessions || changes.ratings || changes.locale || changes.server || changes.auth) {
      persistLocal();
    }
  };
  const readLocal = (): Partial<Pick<PersonalState, "sessions" | "ratings" | "locale">> => {
    try {
      return JSON.parse(readMigratedStorage(localStorage, storageKey, legacyStorageKey) || "{}") ?? {};
    } catch {
      return {};
    }
  };
  // Saved session titles are the user's data, so they wait for the sign-in check.
  ui = { ...ui, locale: readLocal().locale === "ko" ? "ko" : "en" };
  // Private network addresses are always trusted.
  if (privateOrigin) ui.trustPrivateHttp = true;
  // Remember only the chosen model ID for this tab. Never persist a grant or API key.
  if (localDevices && canEnterKey(ui.trustPrivateHttp)) {
    try {
      const id = readMigratedStorage(sessionStorage, codexSelection, legacyCodexSelection);
      if (id) {
        const model: Model = { provider: "codex", id, label: id };
        ui = { ...ui, model, reconnect: model, connections: { codex: { enabled: true, busy: true } } };
      }
    } catch {}
  }
  onChange(ui);

  async function request<T>(
    path: string,
    body?: object,
    key?: string,
    local = false,
    method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  ): Promise<T> {
    // The sign-in check goes first. Everything else waits, and is never sent without an answer.
    if (authPending(ui) && path !== signInCheck) {
      await authAnswered;
      if (authPending(ui)) throw new Error("Could not reach the API. Check that it is running, then retry.");
    }
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = "Bearer " + token;
    if (key) headers["X-Agent-Key"] = key;
    if (body) headers["Content-Type"] = "application/json";
    if (local) headers["X-Agent-Local"] = "1";
    const resolvedMethod = method ?? (body ? "POST" : "GET");
    const response = await fetchApi((local ? localDevices : base) + path, { headers, method: resolvedMethod,
      credentials: local ? "omit" : "same-origin",
      keepalive: path === "/providers/device/disconnect",
      redirect: "error", cache: "no-store", body: body ? JSON.stringify(body) : undefined });
    if (!response.ok) {
      // The session ended on the server, so show the sign-in page again.
      if (response.status === 401 && !local && ui.auth?.required && ui.auth.authenticated) {
        clearAccount("session_ended");
      }
      // The guest cookie ran out, so start over at the sign-in page.
      if (response.status === 401 && !local && ui.auth?.guest) location.reload();
      const detail = (await response.json().catch(() => ({}))).detail;
      const invalid = Array.isArray(detail) && typeof detail[0]?.msg === "string" && detail[0].msg.replace("Value error, ", "");
      throw new Error(typeof detail === "string" ? detail : invalid || "HTTP " + response.status);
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
      if (restoreActive && !current && !requestedSessionId) {
        const savedSession = readMigratedStorage(sessionStorage, activeSession, legacyActiveSession);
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
        id: r.thread_id, title: old?.title || r.prompt.slice(0, 64), runs, kind: r.kind, status: r.status, pinned: old?.pinned,
      };
      if (current?.id !== r.id || old?.status !== r.status) {
        const rest = ui.sessions.filter(s => s.id !== r.thread_id);
        const nextSessions = [entry, ...rest].sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned)).slice(0, 100);
        update({ sessions: nextSessions });
      }
      if (ui.server?.persistent) {
        try { sessionStorage.setItem(activeSession, r.thread_id); } catch {}
        if ((current?.id !== r.id || lastStatus !== r.status) && (r.status === "waiting" || isTerminal(r.status))) {
          void syncSessions(false);
          if (isTerminal(r.status) && runs.length === 1) {
            setTimeout(() => { if (!closed) void syncSessions(false); }, 2500);
          }
        }
      }
    }
    current = r;
    lastStatus = r?.status;
    onRun(state);
  }, token, "fake");

  async function refreshRuntime() {
    if (authLocked(ui) || ui.auth?.guest) return null;
    try {
      const status = await request<RuntimeStatus>("/runtime");
      if (!closed) update({ runtime: status });
      return status;
    } catch {
      return null;
    }
  }

  async function testRuntime(remoteUrl: string, remoteApiKey?: string) {
    if (authLocked(ui)) return { ok: false as const, error: "Sign in required." };
    try {
      const result = await request<RuntimeTestResult>("/runtime/test", {
        remote_url: remoteUrl.trim(),
        ...(remoteApiKey !== undefined ? { remote_api_key: remoteApiKey } : {}),
      });
      return { ok: true as const, result };
    } catch (err) {
      return { ok: false as const, error: errorMessage(err) };
    }
  }

  async function switchRuntime(input: {
    mode: "local" | "remote";
    remote_url?: string;
    remote_api_key?: string;
    clear_api_key?: boolean;
  }) {
    if (authLocked(ui)) return { ok: false as const, error: "Sign in required." };
    const wasManaged = !!ui.server?.managed;
    try {
      const runtimeStatus = await request<RuntimeStatus>("/runtime", input, undefined, false, "PUT");
      if (closed) return { ok: false as const };
      update({ runtime: runtimeStatus });
      const server = await request<NonNullable<PersonalState["server"]>>("/providers/default");
      if (closed) return { ok: false as const };
      if (server.managed) {
        update({ server, models: [serverDefault], connections: {} });
        choose(serverDefault);
        void syncServerModels();
      } else {
        update({ server, models: fixed, serverProviders: undefined });
        if (wasManaged || ui.model.provider === "server") choose(fake);
        if (server.persistent) void syncSavedProviders();
      }
      if (server.persistent) void syncSessions(false);
      return { ok: true as const, runtime: runtimeStatus };
    } catch (err) {
      return { ok: false as const, error: errorMessage(err) };
    }
  }

  const restoreSelection = ui.reconnect;
  const signInError = takeSignInError();
  void request<NonNullable<PersonalState["server"]>>(signInCheck).then(async server => {
    if (closed) {
      finishBootstrap();
      return;
    }
    const auth: AuthStatus = {
      required: !!server.auth_required,
      authenticated: server.authenticated !== false,
      user: server.user,
      methods: visibleMethods(server.sign_in_methods ?? (server.auth_required ? [{ id: "token" }] : [])),
      ...(server.guest ? { guest: true } : {}),
      ...(server.authenticated === false && signInError ? { error: signInError } : {}),
    };
    keepRecordingsInMemory(!!server.guest);
    // A server that stores sessions sends them itself. Only an open one without storage uses the browser's.
    const { sessions = [], ratings = {} } = auth.required || server.guest || server.persistent ? {} : readLocal();
    if (server.guest) {
      update({ server, auth, sessions: [], ratings: {}, stats: undefined, models: guestModels, connections: {} });
      choose(fake);
    } else if (server.managed) {
      update({ server, auth, sessions, ratings, models: [serverDefault], connections: {} });
      choose(serverDefault);
      if (auth.authenticated) {
        void refreshRuntime();
        void syncServerModels();
      }
      if (server.persistent && auth.authenticated) {
        await syncSessions(true);
      }
    } else {
      update({
        server,
        auth,
        sessions,
        ratings,
      });
      if (auth.authenticated) void refreshRuntime();
      if (server.persistent && auth.authenticated) {
        void syncSavedProviders();
        await syncSessions(true);
      }
      if (restoreSelection && !attempts.has("codex")) {
        if (!auth.authenticated) connection("codex", { enabled: false });
        else if (ui.reconnect?.provider === "codex") void connect("codex", "", true);
        else connection("codex", { enabled: false });
      }
    }
    finishBootstrap();
  }).catch(() => {
    if (restoreSelection && !attempts.has("codex")) connection("codex", { enabled: false });
    finishBootstrap();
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
    const kind = providerMark(model);
    if (!["openai", "anthropic"].includes(kind) || !model.id) return;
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

  function connection(provider: string, value: Connection) {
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

  async function connectSaved(saved: SavedProvider) {
    if (authLocked(ui)) return;
    const attempt = (attempts.get(saved.id) || 0) + 1;
    attempts.set(saved.id, attempt);
    const stale = () => closed || attempts.get(saved.id) !== attempt;
    update({ models: ui.models.filter(m => m.provider !== saved.id) });
    connection(saved.id, { enabled: true, busy: true });
    try {
      const catalog = await request<Record<string, string>>(`/providers/saved/${saved.id}/models`, {});
      if (stale()) return;
      const currentSaved = ui.savedProviders.find(item => item.id === saved.id) ?? saved;
      const models: Model[] = Object.entries(catalog).map(([id, label]) => ({
        provider: saved.id as ModelChoice,
        providerType: currentSaved.type,
        providerName: currentSaved.name,
        id,
        label,
      }));
      if (!models.length) throw new Error("No chat models available");
      update({ models: [...ui.models.filter(m => m.provider !== saved.id), ...models] });
      connection(saved.id, { enabled: true });
      const original = models.find(m =>
        (m.provider === ui.reconnect?.provider || m.providerType === ui.reconnect?.provider) && m.id === ui.reconnect?.id);
      if (original) choose(original);
    } catch (err) {
      if (!stale()) connection(saved.id, { enabled: true, error: errorMessage(err) });
    }
  }

  // A managed server holds the keys, so its catalog decides which models can run.
  async function syncServerModels() {
    if (!ui.server?.managed || authLocked(ui)) return;
    const catalog = await request<ServerCatalog>("/providers/catalog").catch(() => undefined);
    if (!catalog || closed || !ui.server?.managed || authLocked(ui)) return;
    const models: Model[] = catalog.default === null ? [] : [serverDefault];
    const serverProviders: ServerProvider[] = [];
    for (const item of catalog.providers) {
      // The API's own providers cannot run on the remote server.
      if (!item.runtimes.includes("remote")) continue;
      if (item.type === "fake") {
        if (catalog.default !== undefined && catalog.default?.provider !== "fake") models.push(fake);
        continue;
      }
      // The API adds a suffix when its own provider of this name has other settings.
      const provider = item.id.split("@")[0] as ModelChoice;
      const mark: ServerProvider["mark"] = (external as readonly string[]).includes(item.type) ? item.type as External : "server";
      serverProviders.push({
        id: provider, name: item.name, mark, models: item.models.length, discovery: item.discovery ?? "off",
        added: item.models.filter(m => m.sources?.includes("static")).map(m => m.id), customized: !!item.customized,
      });
      models.push(...item.models.map(({ id, label }) => ({ provider, providerType: mark, providerName: item.name, id, label })));
    }
    if (!models.length) models.push(serverDefault);
    update({ models, serverProviders });
    const has = (model: Model) => models.find(m => m.provider === model.provider && m.id === model.id);
    const original = ui.reconnect && has(ui.reconnect);
    if (original) choose(original);
    else if (!current && !ui.reconnect && !has(ui.model)) choose(models[0]);
  }

  async function saveDiscovery(id: string, change: DiscoveryChange) {
    if (authLocked(ui)) return { ok: false, error: "Sign in required." };
    try {
      await request(`/providers/settings/${id}`, change, undefined, false, "PATCH");
      await syncServerModels();
      return { ok: true };
    } catch (err) {
      return { ok: false, error: errorMessage(err) };
    }
  }

  async function syncSavedProviders() {
    if (ui.server?.managed || authLocked(ui)) return;
    try {
      const saved = await request<SavedProvider[]>("/providers/saved");
      if (closed) return;
      update({ savedProviders: saved });
      for (const item of saved) {
        const needed = ui.reconnect && (item.id === ui.reconnect.provider || item.type === ui.reconnect.provider);
        if (item.enabled || needed) void connectSaved(item);
        else connection(item.id, { enabled: false });
      }
    } catch {}
  }

  async function addProvider(input: { type: ProviderType; name: string; api_key: string; base_url?: string }) {
    if (authLocked(ui)) return { ok: false, error: "Sign in required." };
    try {
      const created = await request<SavedProvider>("/providers/saved", {
        type: input.type,
        name: input.name.trim(),
        api_key: input.api_key.trim(),
        base_url: input.base_url?.trim() || undefined,
        enabled: true,
      });
      if (closed) return { ok: false };
      update({ savedProviders: [...ui.savedProviders, created] });
      void connectSaved(created);
      return { ok: true, provider: created };
    } catch (err) {
      return { ok: false, error: errorMessage(err) };
    }
  }

  async function updateProvider(
    id: string,
    patch: { name?: string; api_key?: string; base_url?: string; enabled?: boolean } & DiscoveryChange,
  ) {
    if (authLocked(ui)) return { ok: false, error: "Sign in required." };
    try {
      const updated = await request<SavedProvider>(`/providers/saved/${id}`, patch, undefined, false, "PATCH");
      if (closed) return { ok: false };
      const savedProviders = ui.savedProviders.map(item => item.id === id ? updated : item);
      const models = ui.models.map(m => m.provider === id ? { ...m, providerName: updated.name } : m);
      const model = ui.model.provider === id ? { ...ui.model, providerName: updated.name } : ui.model;
      update({ savedProviders, models, model });
      const relist = patch.base_url !== undefined || patch.discovery_enabled !== undefined || patch.models !== undefined;
      if ((patch.api_key?.trim() || relist) && updated.enabled) {
        void connectSaved(updated);
      }
      return { ok: true, provider: updated };
    } catch (err) {
      return { ok: false, error: errorMessage(err) };
    }
  }

  async function deleteProvider(id: string) {
    if (authLocked(ui)) return false;
    try {
      await request<{ ok: boolean }>(`/providers/saved/${id}`, undefined, undefined, false, "DELETE");
      if (closed) return false;
      attempts.set(id, (attempts.get(id) || 0) + 1);
      if (ui.model.provider === id && !ui.reconnect) choose(fake);
      const nextConnections = { ...ui.connections };
      delete nextConnections[id];
      update({
        savedProviders: ui.savedProviders.filter(item => item.id !== id),
        models: ui.models.filter(m => m.provider !== id),
        connections: nextConnections,
      });
      return true;
    } catch (err) {
      update({ error: errorMessage(err) });
      return false;
    }
  }

  async function toggleSaved(id: string, enabled: boolean) {
    if (authLocked(ui)) return;
    const result = await updateProvider(id, { enabled });
    if (!result.ok || !result.provider) return;
    if (enabled) {
      void connectSaved(result.provider);
    } else {
      attempts.set(id, (attempts.get(id) || 0) + 1);
      if (ui.model.provider === id && !ui.reconnect) choose(fake);
      update({ models: ui.models.filter(m => m.provider !== id) });
      connection(id, { enabled: false });
    }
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
      if (!stale()) connection(provider, { enabled: true, error: errorMessage(err) });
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
    } catch (err) { if (sequence === inspection) update({ traceError: errorMessage(err) }); }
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
    requestedSessionId = id;
    await authAnswered;
    if (barred()) return false;
    if (!bootstrapped && !ui.sessions.some(s => s.id === id)) {
      await bootstrapReady;
    }
    if (closed || authLocked(ui)) return false;
    if (requestedSessionId !== id) return false;
    let session = ui.sessions.find(s => s.id === id);
    if (!session && ui.server?.persistent) {
      await syncSessions(false);
      if (closed || requestedSessionId !== id) return false;
      session = ui.sessions.find(s => s.id === id);
    }
    if (!session) {
      const detail = await request<SessionDetail>("/sessions/" + encodeURIComponent(id)).catch(() => undefined);
      if (closed || requestedSessionId !== id) return false;
      if (detail?.session) session = detail.session;
    }
    const ids = session?.runs?.length ? session.runs : [id];
    const loaded = await client.load(ids[ids.length - 1], ids.slice(0, -1));
    if (loaded && current) {
      requestedSessionId = current.thread_id;
      if (ui.server?.persistent) {
        try { sessionStorage.setItem(activeSession, current.thread_id); } catch {}
      }
      const wantedProvider = current?.provider || "server";
      const model = ui.models.find(m =>
        (m.provider === wantedProvider || m.providerType === wantedProvider) && (!m.id || m.id === current?.model_label));
      if (model) choose(model);
      else {
        const provider = wantedProvider as ModelChoice;
        const id = current.model_label || "";
        client.configure(provider, "", id);
        const reconnect = { provider, id, label: id };
        update({ model: reconnect, reconnect });
        const saved = ui.savedProviders.find(item => item.id === provider || item.type === provider);
        if (saved && !ui.connections[saved.id]?.busy) {
          void connectSaved(saved);
        } else if ((provider === "codex" || provider === "copilot") && localDevices && !ui.connections[provider]?.busy) {
          void connect(provider, "", true);
        }
      }
    }
    return loaded;
  }

  async function signIn(accessToken: string) {
    const trimmed = accessToken.trim();
    if (!trimmed) return false;
    const methods = ui.auth?.methods;
    update({ auth: { required: !!ui.auth?.required, authenticated: !!ui.auth?.authenticated, user: ui.auth?.user, methods, busy: true, error: "" } });
    try {
      const res = await request<{ authenticated: boolean; user?: string | null }>("/auth/session", { token: trimmed });
      update({ auth: { required: true, authenticated: res.authenticated, user: res.user, methods }, error: "" });
      await syncSessions(true);
      void syncServerModels();
      if (ui.server?.persistent) void syncSavedProviders();
      return true;
    } catch (err) {
      update({ auth: { required: true, authenticated: false, user: null, methods, error: errorMessage(err) } });
      return false;
    }
  }

  // The page starts over, so nothing from before stays on screen.
  async function enterGuest() {
    if (!ui.auth || ui.auth.busy) return;
    update({ auth: { ...ui.auth, busy: true, error: "" } });
    try {
      await request("/auth/guest", {});
      location.reload();
    } catch (err) {
      update({ auth: { ...ui.auth, busy: false, error: errorMessage(err) } });
    }
  }

  function startSignIn(method: SignInMethod) {
    if (!method.url) return;
    if (ui.auth) update({ auth: { ...ui.auth, busy: true, error: "" } });
    location.assign(`${base}${method.url}?return_to=${encodeURIComponent(location.pathname + location.search)}`);
  }

  function clearAccount(error = "") {
    client.reset();
    try { sessionStorage.removeItem(activeSession); } catch {}
    const required = !!ui.auth?.required;
    if (ui.server?.managed) choose(serverDefault);
    update({
      sessions: [],
      ratings: {},
      observations: {},
      savedProviders: [],
      serverProviders: undefined,
      models: ui.server?.managed ? [serverDefault] : fixed,
      stats: undefined,
      error: "",
      traceError: "",
      auth: { required, authenticated: !required, user: null, methods: ui.auth?.methods, error },
    });
  }

  async function signOut() {
    for (const provider of external) drop(provider);
    const guest = ui.auth?.guest;
    await request("/auth/logout", {}).catch(() => {});
    if (guest) return location.reload();
    clearAccount();
    if (!ui.auth?.required && ui.server?.persistent) await syncSessions(false);
  }

  async function renameSession(id: string, title: string) {
    const cleaned = title.trim().replace(/\s+/g, " ").slice(0, 64);
    if (!cleaned || authLocked(ui)) return false;
    const previous = ui.sessions;
    update({ sessions: ui.sessions.map(s => s.id === id ? { ...s, title: cleaned } : s) });
    if (ui.server?.persistent) {
      try {
        await request<{ ok: boolean }>(`/sessions/${id}`, { title: cleaned }, undefined, false, "PATCH");
      } catch (err) {
        update({ sessions: previous, error: errorMessage(err) });
        return false;
      }
    }
    return true;
  }

  async function pinSession(id: string, pinned: boolean) {
    if (authLocked(ui)) return false;
    const previous = ui.sessions;
    const next = ui.sessions.map(s => s.id === id ? { ...s, pinned } : s)
      .sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned));
    update({ sessions: next });
    if (ui.server?.persistent) {
      try {
        await request<{ ok: boolean }>(`/sessions/${id}`, { pinned }, undefined, false, "PATCH");
      } catch (err) {
        update({ sessions: previous, error: errorMessage(err) });
        return false;
      }
    }
    return true;
  }

  async function deleteSession(id: string) {
    if (authLocked(ui)) return false;
    const previous = ui.sessions;
    const wasOpen = current?.thread_id === id;
    if (ui.server?.persistent) {
      try {
        await request<{ ok: boolean }>(`/sessions/${id}`, undefined, undefined, false, "DELETE");
      } catch (err) {
        update({ error: errorMessage(err) });
        return false;
      }
    }
    update({ sessions: previous.filter(s => s.id !== id) });
    if (wasOpen) {
      client.reset();
      if (ui.server?.persistent) {
        try { sessionStorage.removeItem(activeSession); } catch {}
      }
    }
    if (ui.server?.persistent) void syncSessions(false);
    return true;
  }

  async function forkSession(threadId: string, runId?: string, title?: string) {
    if (authLocked(ui) || !ui.server?.persistent) return null;
    try {
      const forked = await request<{ session_id: string; title: string; runs: string[]; checkpoint_id?: string | null }>(
        `/sessions/${threadId}/fork`,
        { ...(runId ? { run_id: runId } : {}), ...(title ? { title } : {}) },
      );
      await syncSessions(false);
      await open(forked.session_id);
      return forked.session_id;
    } catch (err) {
      update({ error: errorMessage(err) });
      return null;
    }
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
    ...client, choose, setEffort, connect, inspect, followTrace, open, signIn, startSignIn, enterGuest, signOut, syncSessions,
    renameSession, pinSession, deleteSession, forkSession,
    addProvider, updateProvider, deleteProvider, toggleSaved, connectSaved, syncSavedProviders, saveDiscovery,
    refreshRuntime, testRuntime, switchRuntime,
    overview: () => request<Overview>("/observability"),
    runDetail: (id: string) => request<Run>("/runs/" + id),
    sessionDetail: (id: string) => request<SessionDetail>("/sessions/" + encodeURIComponent(id)),
    privateOrigin, localDevices: !!localDevices,
    reset() {
      requestedSessionId = "";
      client.reset();
      if (ui.server?.persistent) {
        try { sessionStorage.removeItem(activeSession); } catch {}
      }
      if (ui.reconnect) choose(fake);
      update({ error: "" });
    },
    async start(kind: Kind, prompt: string) {
      if (ui.reconnect || barred()) return false;
      const started = await client.start(kind, prompt);
      // A refused run may mean that the session ended. This request shows the sign-in page if so.
      if (!started && ui.auth?.required) void syncSessions();
      if (!started && ui.auth?.guest) void request("/observability").catch(() => {});
      return started;
    },
    decide(approved: boolean) {
      if (barred() || (approved && ui.reconnect)) return Promise.resolve(false);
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
      } catch (err) { update({ error: errorMessage(err) }); }
      finally { update({ pending: undefined }); }
    },
    close() {
      window.removeEventListener("pagehide", release);
      closed = true;
      finishBootstrap();
      for (const provider of external) disconnect(provider);
      client.close();
    },
  };
}

export type Personal = ReturnType<typeof createPersonal>;
