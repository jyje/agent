import type { components } from "./schema.js";

// Langfuse-style Observability: every session, trace and span in one data grid.
type Schemas = components["schemas"];
// The API always fills defaulted fields, so the grid can rely on them.
type Filled<T> = { [K in keyof T]-?: Exclude<T[K], undefined> };
type Usage = Filled<Schemas["UsageSummary"]>;
export type SessionRow = Filled<Omit<Schemas["SessionRow"], "usage">> & { usage: Usage };
export type TraceRow = Filled<Omit<Schemas["TraceRow"], "usage">> & {
  usage: Usage;
  ttft_ms?: number | null;
  tps?: number | null;
};
export type SpanRow = Filled<Schemas["SpanRow"]>;
export type Overview = { sessions: SessionRow[]; traces: TraceRow[]; spans: SpanRow[] };
export type ObserveTab = "sessions" | "traces" | "spans";
export type ObserveSelection = { tab: ObserveTab; id: string } | undefined;

export const emptyOverview: Overview = { sessions: [], traces: [], spans: [] };
export const observeTabs: readonly ObserveTab[] = ["sessions", "traces", "spans"];

export function formatLatency(ms?: number | null) {
  if (ms == null) return "–";
  if (ms < 1) return "<1 ms";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(2)} s`;
  return `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`;
}

export function formatTime(seconds?: number | null, locale = "en") {
  if (seconds == null) return "–";
  return new Date(seconds * 1000).toLocaleString(locale, {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}

export function formatTokens(input?: number | null, output?: number | null) {
  const total = (input ?? 0) + (output ?? 0);
  return total ? `${total.toLocaleString()}` : "–";
}

export const shortId = (id: string) => id.slice(0, 8);

function haystack(row: SessionRow | TraceRow | SpanRow) {
  const values: unknown[] = Object.values(row);
  if ("models" in row) values.push(...row.models);
  return values.filter(v => typeof v === "string").join(" ").toLowerCase();
}

export function filterRows<T extends SessionRow | TraceRow | SpanRow>(rows: readonly T[], query: string) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return words.length ? rows.filter(row => words.every(word => haystack(row).includes(word))) : [...rows];
}

export function overviewTotals(data: Overview) {
  const latencies = data.traces.map(t => t.latency_ms).filter((v): v is number => v != null);
  const rated = data.traces.filter(t => t.rating != null);
  return {
    sessions: data.sessions.length,
    traces: data.traces.length,
    spans: data.spans.length,
    calls: data.traces.reduce((sum, t) => sum + t.usage.calls, 0),
    tokens: data.traces.reduce((sum, t) => sum + t.usage.total_tokens, 0),
    avgLatency: latencies.length ? latencies.reduce((a, b) => a + b, 0) / latencies.length : undefined,
    errors: data.traces.reduce((sum, t) => sum + t.errors, 0),
    positive: rated.length ? Math.round(rated.filter(t => t.rating === 1).length / rated.length * 100) : undefined,
  };
}

// Spans of one trace in tree order, placed on a shared time axis for the waterfall.
export function waterfall(spans: readonly SpanRow[]) {
  if (!spans.length) return [];
  const start = Math.min(...spans.map(s => s.started_at ?? Infinity));
  const end = Math.max(...spans.map(s => (s.started_at ?? start) + s.duration_ms / 1000));
  const total = Math.max(end - start, 1e-6);
  const ids = new Set(spans.map(s => s.id));
  const children = new Map<string | undefined, SpanRow[]>();
  for (const span of [...spans].sort((a, b) => (a.started_at ?? 0) - (b.started_at ?? 0))) {
    const key = span.parent && ids.has(span.parent) ? span.parent : undefined;
    children.set(key, [...(children.get(key) ?? []), span]);
  }
  const visit = (parent: string | undefined, depth: number): Array<SpanRow & { depth: number; offset: number; width: number }> =>
    (children.get(parent) ?? []).flatMap(span => [{
      ...span, depth,
      offset: ((span.started_at ?? start) - start) / total * 100,
      width: Math.max(span.duration_ms / 1000 / total * 100, 0.4),
    }, ...visit(span.id, depth + 1)]);
  return visit(undefined, 0);
}

// Rows tied to the selection: a session's traces, a trace's spans, a span's trace.
export function related(data: Overview, selection: ObserveSelection) {
  if (!selection) return undefined;
  const { tab, id } = selection;
  if (tab === "sessions") {
    const session = data.sessions.find(s => s.id === id);
    return session && { tab, session, traces: data.traces.filter(t => t.session === id) };
  }
  if (tab === "traces") {
    const trace = data.traces.find(t => t.id === id);
    return trace && { tab, trace, spans: waterfall(data.spans.filter(s => s.trace === id)) };
  }
  const span = data.spans.find(s => s.id === id);
  return span && { tab, span, trace: data.traces.find(t => t.id === span.trace) };
}
