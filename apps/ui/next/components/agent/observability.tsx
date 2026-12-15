"use client";

import { useEffect } from "react";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import type { Run } from "@workbench/api-client";
import { authLocked, spanTree, traceUsage, workspaceSummary } from "@workbench/api-client/personal";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Controls } from "./model-settings";

// Observability renders in the main column beside the sidebar.
export function Observability({ ui, api, t, disabled, show, run, timeline, onOpened }:
  Controls & { run?: Run; timeline: Run[]; onOpened: () => void }) {
  useEffect(() => {
    if (run) return api?.followTrace(run.id, run.status);
  }, [api, run?.id, run?.status]);
  const observation = run && ui.observations[run.id];
  const tree = spanTree(observation);
  const usage = traceUsage(observation);
  const summary = workspaceSummary(ui);
  return <div className="orbit-observe">
    <p className="text-sm text-muted-foreground">{t.scoreHint}</p>
    <div className="orbit-stats">
      <div className="score-overview">
        <ThumbsUp />{summary.helpful}<ThumbsDown />{summary.unhelpful}
        {summary.approvalRate !== undefined && <small>{t.approvalRate} {summary.approvalRate}%</small>}
      </div>
      {(summary.calls > 0 || summary.runs > 0) && <p className="orbit-usage">
        {t.calls} · {summary.calls}{summary.total_tokens > 0 && ` · ${t.totalTokens} ${summary.total_tokens.toLocaleString()} (${t.input} ${summary.input_tokens.toLocaleString()} / ${t.output} ${summary.output_tokens.toLocaleString()})`}
      </p>}
    </div>
    <form onSubmit={async event => { event.preventDefault();
      const id = String(new FormData(event.currentTarget).get("run")).trim();
      if (await api?.open(id)) onOpened(); }}>
      <Input name="run" placeholder={t.runId} pattern="[a-fA-F0-9-]{36}" required /><Button disabled={disabled || authLocked(ui)}>{t.open}</Button>
    </form>
    {run ? <div className="trace-panel">
      <h3>{t.session}</h3><code>{run.thread_id}</code>
      <nav aria-label={t.trace}>{timeline.filter(item => item.thread_id === run.thread_id).map((item, i) =>
        <Button key={item.id} size="sm" variant={item.id === run.id ? "default" : "outline"}
          title={item.prompt} onClick={() => show("observe", item)}>{t.trace} {i + 1}</Button>)}</nav>
      <details><summary>{t.detail}</summary><strong>{t.trace}</strong><code>{run.trace_id}</code>
        <strong>{t.run}</strong><code>{run.id}</code></details>
      <details className="trace-result"><summary>{t.result} · {t[run.status]}</summary>
        <strong>{t.input}</strong><p>{run.prompt}</p><strong>{t.output}</strong>
        <p>{run.workflow_brief || run.output || run.error || t[run.status]}</p>
      </details>
      <div className="orbit-language"><h3>{t.spans} · {tree.length}</h3>
        <Button size="sm" variant="ghost" onClick={() => api?.inspect(run)}>{t.refresh}</Button></div>
      <p role="status">
        {t.calls} · {usage.calls}
        {usage.total_tokens > 0 && ` · ${t.totalTokens} ${usage.total_tokens.toLocaleString()} (${t.input} ${usage.input_tokens.toLocaleString()} / ${t.output} ${usage.output_tokens.toLocaleString()})`}
        {run.status === "running" && " · " + t.autoRefresh}
      </p>
      {ui.traceError && <p role="alert">{ui.traceError}</p>}
      {tree.map(s => <details key={s.id} className="orbit-span" style={{ marginInlineStart: s.depth * 12 }}
          data-failed={s.failed} data-inference={!!s.inference}>
        <summary><strong>{s.inference ? t.inference : s.name}</strong><span>{s.duration_ms} ms</span>
          {s.inference && <small>{s.inference.provider} · {s.inference.model}</small>}
        </summary>
        {s.inference && <p>
          {s.inference.input_tokens != null && <>{t.input} {s.inference.input_tokens} · {t.output} {s.inference.output_tokens} tok<br /></>}
          {s.inference.tools.join(", ") || (s.inference.characters ?? 0) + " " + t.characters}
        </p>}
        <code>{s.id}</code>
      </details>)}
    </div> : <p>{t.noTrace}</p>}
    {ui.error && <p role="alert">{ui.error}</p>}
  </div>;
}
