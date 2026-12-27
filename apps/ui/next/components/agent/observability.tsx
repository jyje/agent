"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ExternalLink, RefreshCw, X } from "lucide-react";
import { errorMessage, type Run } from "@workbench/api-client";
import {
  emptyOverview, filterRows, formatLatency, formatTime, formatTokens, observeTabs, overviewTotals, related, shortId,
  type ObserveSelection, type ObserveTab, type Overview, type SpanRow,
} from "@workbench/api-client/observability";
import type { Personal, PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// Langfuse-style data grid: every session, trace and span, with a detail panel for the selected row.
export function Observability({ ui, api, t, focus, onOpen }:
  {
    ui: Pick<PersonalState, "sessions" | "ratings" | "locale">;
    api?: Pick<Personal, "overview" | "runDetail">;
    t: Copy;
    focus?: string;
    // Without it, sessions cannot be opened from the grid.
    onOpen?: (session: string) => void;
  }) {
  const [data, setData] = useState<Overview>(emptyOverview);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<ObserveTab>(focus ? "traces" : "sessions");
  const [query, setQuery] = useState("");
  const [selection, setSelection] = useState<ObserveSelection>(focus ? { tab: "traces", id: focus } : undefined);
  const [detail, setDetail] = useState<Run>();
  const sequence = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  const load = useCallback(async () => {
    if (!api) return;
    const current = ++sequence.current;
    setLoading(true);
    let next: Overview | undefined;
    try {
      next = await api.overview();
      if (current === sequence.current) { setData(next); setError(""); }
    } catch (err) {
      if (current === sequence.current) setError(errorMessage(err));
    } finally {
      if (current === sequence.current) setLoading(false);
    }
    clearTimeout(timer.current);
    // Only a running trace changes on its own.
    if (current === sequence.current && next?.traces.some(row => row.status === "running")) timer.current = setTimeout(load, 1500);
  }, [api]);
  const sessionKey = ui.sessions.map(s => `${s.id}:${s.status}:${s.runs.length}`).join();
  const ratingKey = Object.entries(ui.ratings).map(([id, r]) => `${id}:${r.value}:${r.sync}`).join();
  useEffect(() => { void load(); }, [load, sessionKey, ratingKey]);
  useEffect(() => () => { sequence.current++; clearTimeout(timer.current); }, []);

  // Rows toggle the panel; links inside the panel always move to their target.
  const pick = useCallback((next: ObserveTab, id: string, toggle = false) => {
    setTab(next);
    setSelection(current => toggle && current?.tab === next && current.id === id ? undefined : { tab: next, id });
  }, []);
  useEffect(() => { if (focus) pick("traces", focus); }, [focus, pick]);
  useEffect(() => {
    document.querySelector(".obs-grid tr[aria-selected='true']")?.scrollIntoView({ block: "nearest" });
  }, [selection, tab]);

  const totals = overviewTotals(data);
  const rows = useMemo(() => ({
    sessions: filterRows(data.sessions, query),
    traces: filterRows(data.traces, query),
    spans: filterRows(data.spans, query),
  }), [data, query]);
  const picked = related(data, selection);
  const traceId = picked?.tab === "traces" ? picked.trace.id : undefined;
  useEffect(() => {
    setDetail(undefined);
    if (!traceId || !api) return;
    let live = true;
    api.runDetail(traceId).then(run => { if (live) setDetail(run); }, () => { /* The row keeps its stored metrics. */ });
    return () => { live = false; };
  }, [api, traceId]);

  const selected = (kind: ObserveTab, id: string) => selection?.tab === kind && selection.id === id;
  const typeLabel = (type: SpanRow["type"]) => type === "generation" ? t.generation : type === "tool" ? t.tool : t.span;
  const sessionFeedback = (sessionId: string) => {
    const rated = data.traces.filter(item => item.session === sessionId && item.rating != null);
    if (!rated.length) return "–";
    const good = rated.filter(item => item.rating === 1).length;
    const bad = rated.length - good;
    if (good && bad) return `${t.good} ${good} · ${t.bad} ${bad}`;
    return good ? `${t.good}${good > 1 ? ` (${good})` : ""}` : `${t.bad}${bad > 1 ? ` (${bad})` : ""}`;
  };
  const row = (kind: ObserveTab, id: string) => ({
    tabIndex: 0, "aria-selected": selected(kind, id),
    onClick: () => pick(kind, id, true),
    onKeyDown: (event: React.KeyboardEvent) => { if (event.key === "Enter") pick(kind, id, true); },
  });
  const status = (value: Run["status"]) => <span className="obs-status" data-status={value}>{t[value]}</span>;
  const locale = ui.locale;

  return <div className="agent-observe" data-detail={!!picked}>
    <div className="obs-metrics" role="list" aria-label={t.workspaceUsage}>
      <div role="listitem"><span>{t.sessions}</span><strong>{totals.sessions}</strong></div>
      <div role="listitem"><span>{t.traces}</span><strong>{totals.traces}</strong></div>
      <div role="listitem"><span>{t.calls}</span><strong>{totals.calls}</strong></div>
      <div role="listitem"><span>{t.totalTokens}</span><strong>{totals.tokens.toLocaleString()}</strong></div>
      <div role="listitem"><span>{t.avgLatency}</span><strong>{formatLatency(totals.avgLatency)}</strong></div>
      <div role="listitem" data-alert={totals.errors > 0}><span>{t.errors}</span><strong>{totals.errors}</strong></div>
      <div role="listitem"><span>{t.approvalRate}</span><strong>{totals.positive == null ? "–" : totals.positive + "%"}</strong></div>
    </div>

    <div className="obs-toolbar">
      <div className="obs-tabs" role="tablist">
        {observeTabs.map(item => <button key={item} type="button" role="tab" aria-selected={tab === item} onClick={() => setTab(item)}>
          {t[item]} <small>{rows[item].length}</small>
        </button>)}
      </div>
      <Input value={query} onChange={event => setQuery(event.target.value)} type="search" placeholder={t.filter} aria-label={t.filter} />
      <Button size="icon-sm" variant="ghost" aria-label={t.refresh} title={t.refresh} data-loading={loading} onClick={() => void load()}>
        <RefreshCw />
      </Button>
    </div>
    {error && <p role="alert">{error}</p>}

    <div className="obs-body">
      <div className="obs-grid" role="tabpanel" tabIndex={0}>
        {tab === "sessions" && <table>
          <thead><tr>
            <th>{t.session}</th><th>{t.started}</th><th>{t.status}</th><th className="num">{t.traces}</th>
            <th className="num">{t.duration}</th><th className="num">{t.calls}</th><th className="num">{t.totalTokens}</th><th>{t.model}</th><th>{t.feedback}</th>
          </tr></thead>
          <tbody>{rows.sessions.map(r => <tr key={r.id} {...row("sessions", r.id)}>
            <td className="obs-name"><span>{r.title}</span><code>{shortId(r.id)}</code></td>
            <td>{formatTime(r.started_at, locale)}</td><td>{status(r.status)}</td>
            <td className="num">{r.traces}</td><td className="num">{formatLatency(r.latency_ms)}</td>
            <td className="num">{r.usage.calls}</td>
            <td className="num">{formatTokens(r.usage.input_tokens, r.usage.output_tokens)}</td>
            <td className="obs-muted">{r.models.join(", ") || "–"}</td>
            <td>{sessionFeedback(r.id)}</td>
          </tr>)}</tbody>
        </table>}
        {tab === "traces" && <table>
          <thead><tr>
            <th>{t.time}</th><th>{t.name}</th><th>{t.session}</th><th>{t.status}</th><th className="num">{t.latency}</th>
            <th className="num">{t.spans}</th><th className="num">{t.totalTokens}</th><th>{t.model}</th><th>{t.feedback}</th>
          </tr></thead>
          <tbody>{rows.traces.map(r => <tr key={r.id} {...row("traces", r.id)}>
            <td>{formatTime(r.started_at, locale)}</td>
            <td className="obs-name"><span>{r.name}</span><code>{shortId(r.id)}</code></td>
            <td><code>{shortId(r.session)}</code></td><td>{status(r.status)}</td>
            <td className="num">{formatLatency(r.latency_ms)}</td><td className="num">{r.spans}</td>
            <td className="num">{formatTokens(r.usage.input_tokens, r.usage.output_tokens)}</td>
            <td className="obs-muted">{r.model || "–"}</td>
            <td>{r.rating == null ? "–" : r.rating ? t.good : t.bad}</td>
          </tr>)}</tbody>
        </table>}
        {tab === "spans" && <table>
          <thead><tr>
            <th>{t.time}</th><th>{t.name}</th><th>{t.type}</th><th>{t.trace}</th>
            <th className="num">{t.duration}</th><th>{t.model}</th><th className="num">{t.totalTokens}</th>
          </tr></thead>
          <tbody>{rows.spans.map(r => <tr key={r.trace + r.id} data-failed={r.failed} {...row("spans", r.id)}>
            <td>{formatTime(r.started_at, locale)}</td>
            <td className="obs-name"><span>{r.name}</span></td>
            <td><span className="obs-type" data-type={r.type}>{typeLabel(r.type)}</span></td>
            <td><code>{shortId(r.trace)}</code></td>
            <td className="num">{formatLatency(r.duration_ms)}</td>
            <td className="obs-muted">{r.model || "–"}</td>
            <td className="num">{formatTokens(r.input_tokens, r.output_tokens)}</td>
          </tr>)}</tbody>
        </table>}
        {!rows[tab].length && <p className="obs-empty">{loading ? t.loading : t.noRows}</p>}
      </div>

      {picked && <aside className="obs-detail" aria-label={t.detail}>
        <header>
          <small>{t[picked.tab]}</small>
          <Button size="icon-sm" variant="ghost" aria-label={t.close} onClick={() => setSelection(undefined)}><X /></Button>
        </header>

        {picked.tab === "sessions" && <>
          <h3>{picked.session.title}</h3><code>{picked.session.id}</code>
          <dl>
            <div><dt>{t.status}</dt><dd>{status(picked.session.status)}</dd></div>
            <div><dt>{t.traces}</dt><dd>{picked.session.traces}</dd></div>
            <div><dt>{t.duration}</dt><dd>{formatLatency(picked.session.latency_ms)}</dd></div>
            <div><dt>{t.calls}</dt><dd>{picked.session.usage.calls}</dd></div>
            <div><dt>{t.input}</dt><dd>{picked.session.usage.input_tokens.toLocaleString()} tok</dd></div>
            <div><dt>{t.output}</dt><dd>{picked.session.usage.output_tokens.toLocaleString()} tok</dd></div>
            <div><dt>{t.errors}</dt><dd>{picked.session.errors}</dd></div>
            <div><dt>{t.started}</dt><dd>{formatTime(picked.session.started_at, locale)}</dd></div>
          </dl>
          {onOpen && <Button size="sm" variant="outline" onClick={() => onOpen(picked.session.id)}><ExternalLink />{t.openSession}</Button>}
          <h4>{t.traces}</h4>
          <ol className="obs-list">{picked.traces.map(r => <li key={r.id}>
            <button type="button" onClick={() => pick("traces", r.id)}>
              <span>{r.name}</span>
              <small>{formatLatency(r.latency_ms)} · {formatTokens(r.usage.input_tokens, r.usage.output_tokens)} tok</small>
            </button>
          </li>)}</ol>
        </>}

        {picked.tab === "traces" && <>
          <h3>{picked.trace.name}</h3><code>{picked.trace.id}</code>
          <dl>
            <div><dt>{t.status}</dt><dd>{status(picked.trace.status)}</dd></div>
            <div><dt>{t.latency}</dt><dd>{formatLatency(picked.trace.latency_ms)}</dd></div>
            {picked.trace.ttft_ms != null && <div><dt>{t.ttft}</dt><dd>{formatLatency(picked.trace.ttft_ms)}</dd></div>}
            {picked.trace.tps != null && <div><dt>{t.speed}</dt><dd>{picked.trace.tps.toFixed(1)} tok/s</dd></div>}
            <div><dt>{t.model}</dt><dd>{picked.trace.model || "–"}{picked.trace.provider && <small> · {picked.trace.provider}</small>}</dd></div>
            <div><dt>{t.calls}</dt><dd>{picked.trace.usage.calls}</dd></div>
            <div><dt>{t.input}</dt><dd>{picked.trace.usage.input_tokens.toLocaleString()} tok</dd></div>
            <div><dt>{t.output}</dt><dd>{picked.trace.usage.output_tokens.toLocaleString()} tok</dd></div>
            <div><dt>{t.spans}</dt><dd>{picked.trace.spans}</dd></div>
            <div><dt>{t.session}</dt><dd><button type="button" className="obs-link" onClick={() => pick("sessions", picked.trace.session)}>{shortId(picked.trace.session)}</button></dd></div>
          </dl>
          <section className="obs-io">
            <h4>{t.input}</h4><pre>{detail?.prompt ?? picked.trace.name}</pre>
            <h4>{t.output}</h4><pre>{detail ? (detail.workflow_brief || detail.output || detail.error || t[detail.status]) : t.loading}</pre>
          </section>
          <h4>{t.timeline}</h4>
          <ol className="obs-waterfall">{picked.spans.map(s => <li key={s.id} data-type={s.type} data-failed={s.failed}>
            <button type="button" style={{ paddingInlineStart: `${s.depth * 0.75 + 0.4}rem` }} onClick={() => pick("spans", s.id)}>
              <span>{s.name}</span><small>{formatLatency(s.duration_ms)}</small>
            </button>
            <div><i style={{ marginInlineStart: `${s.offset}%`, width: `${s.width}%` }} /></div>
          </li>)}</ol>
        </>}

        {picked.tab === "spans" && <>
          <h3>{picked.span.name}</h3><code>{picked.span.id}</code>
          <dl>
            <div><dt>{t.type}</dt><dd><span className="obs-type" data-type={picked.span.type}>{typeLabel(picked.span.type)}</span></dd></div>
            <div><dt>{t.duration}</dt><dd>{formatLatency(picked.span.duration_ms)}</dd></div>
            <div><dt>{t.started}</dt><dd>{formatTime(picked.span.started_at, locale)}</dd></div>
            <div><dt>{t.status}</dt><dd>{picked.span.failed ? t.failed : t.completed}</dd></div>
            {picked.span.model && <div><dt>{t.model}</dt><dd>{picked.span.model}</dd></div>}
            {picked.span.input_tokens != null && <div><dt>{t.input}</dt><dd>{picked.span.input_tokens} tok</dd></div>}
            {picked.span.output_tokens != null && <div><dt>{t.output}</dt><dd>{picked.span.output_tokens} tok</dd></div>}
            <div><dt>{t.parent}</dt><dd><code>{picked.span.parent || "–"}</code></dd></div>
          </dl>
          {picked.trace && <Button size="sm" variant="outline" onClick={() => pick("traces", picked.trace!.id)}>
            <span className="truncate">{t.trace} · {picked.trace.name}</span>
          </Button>}
        </>}
      </aside>}
    </div>
  </div>;
}
