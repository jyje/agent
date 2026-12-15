"use client";

import { Activity, Copy as CopyIcon, Check, ChevronDown, CircleOff, FlaskConical, Search, Server, Settings, ThumbsDown, ThumbsUp } from "lucide-react";
import { Popover } from "radix-ui";
import { useEffect, useState } from "react";
import Image from "next/image";
import openai from "@lobehub/icons-static-svg/icons/openai.svg";
import codex from "@lobehub/icons-static-svg/icons/codex-color.svg";
import nim from "@lobehub/icons-static-svg/icons/nvidia-color.svg";
import copilot from "@lobehub/icons-static-svg/icons/copilot-color.svg";
import { canEnterKey, isTerminal, type Kind, type ModelChoice, type Run } from "@workbench/api-client";
import { authLocked, copyDeviceCode, spanTree, traceUsage, workspaceSummary, inference, choices, external, names, type Personal, type PersonalState } from "@workbench/api-client/personal";
import { modeText, type Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";

export type Panel = "settings" | "observe" | null;
export type Controls = { ui: PersonalState; api?: Personal; t: Copy; disabled: boolean; show: (panel: Panel, run?: Run) => void };

const marks = { openai, codex, nim, copilot };

function Mark({ id }: { id: ModelChoice }) {
  if (id === "fake") return <FlaskConical />;
  if (id === "server") return <Server />;
  if (id === "none") return <CircleOff />;
  return <Image unoptimized className="provider-mark" src={marks[id]} alt="" width={20} height={20} />;
}

export function ModelPicker({ ui, api, t, disabled, show, kind }: Controls & {kind: Kind}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const options = choices(ui, kind, search);
  const selected = ui.model;
  const label = selected.provider === "none" ? t.none : selected.provider === "server" ? t.server : selected.label;
  return <div className="model-picker">
    <Popover.Root open={open} onOpenChange={v => { setSearch(""); setOpen(v); }}>
      <Popover.Trigger asChild>
        <Button type="button" variant="ghost" size="sm" disabled={disabled} aria-label={t.choose} title={label}>
          <Mark id={selected.provider} /><span>{label}</span><ChevronDown />
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="start" sideOffset={8} className="orbit-menu" aria-label={t.choose}>
          <label><Search /><Input placeholder={t.search} value={search} onChange={e => setSearch(e.target.value)} /></label>
          <div className="model-list">
            {options.map(m => <Button key={m.provider + m.id} variant="ghost" type="button"
              aria-pressed={selected.provider === m.provider && selected.id === m.id}
              onClick={() => { if (api?.choose(m)) setOpen(false); }}>
              <Mark id={m.provider} />
              <span>{m.provider === "none" ? t.none : m.provider === "server" ? t.server : m.label}
                <small>{m.id ? names[m.provider] + (m.id !== m.label ? " · " + m.id : "") : m.provider === "fake" ? t.fake : ""}</small>
              </span>
              {selected.provider === m.provider && selected.id === m.id && <Check />}
            </Button>)}
            {!options.length && <p>{t.empty}</p>}
          </div>
          <Button variant="ghost" onClick={() => { setOpen(false); show("settings"); }}><Settings />{t.settings}</Button>
          <small>{t.newThread}</small>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
    {selected.provider !== "none" && <small>{modeText(inference(ui, kind), t)}</small>}
  </div>;
}

export function Feedback({ run, controls }: { run: Run; controls: Controls }) {
  const { t, ui, api, show } = controls;
  const rating = ui.ratings[run.id];
  return <div className="orbit-actions">
    {isTerminal(run.status) && [1, 0].map(v => <Button key={v} variant="ghost" size="icon-sm" aria-pressed={rating?.value === v}
      disabled={!!ui.pending} aria-label={v ? t.good : t.bad} title={v ? t.good : t.bad}
      onClick={() => api?.rate(run.id, v)}>{v ? <ThumbsUp /> : <ThumbsDown />}</Button>)}
    <Button variant="ghost" size="icon-sm" title={t.inspect} aria-label={t.inspect} onClick={() => show("observe", run)}><Activity /></Button>
    {rating && (rating.sync === "retry" ? <Button variant="ghost" size="sm" onClick={() => api?.rate(run.id, rating.value)}>{t.retry}</Button>
      : <small>{rating.sync === "sent" ? t.sent : t.saved}</small>)}
  </div>;
}

function DeviceCode({ code, t }: { code: string; t: Copy }) {
  const [copied, setCopied] = useState<boolean>();
  return <>
    <Button type="button" variant="outline" className="device-code" aria-label={copied ? t.copied : t.copyCode}
      onClick={() => copyDeviceCode(code, setCopied)}>
      <code>{code}</code>{copied ? <Check /> : <CopyIcon />}
    </Button>
    <small role="status">{copied ? t.copied : copied === false ? t.copyFailed : ""}</small>
  </>;
}

export function ModelSettings({ ui, api, t, disabled, show, panel, run, timeline }: Controls & { panel: Panel; run?: Run; timeline: Run[] }) {
  useEffect(() => {
    if (panel === "observe" && run) return api?.followTrace(run.id, run.status);
  }, [api, panel, run?.id, run?.status]);
  const observation = run && ui.observations[run.id];
  const tree = spanTree(observation);
  const usage = traceUsage(observation);
  const summary = workspaceSummary(ui);
  return <Sheet open={!!panel} onOpenChange={open => { if (!open) show(null); }}>
    <SheetContent className="orbit-sheet">
      <SheetHeader>
        <SheetTitle>{panel === "observe" ? t.observe : t.settings}</SheetTitle>
        <SheetDescription>{panel === "observe" ? t.scoreHint : t.settingsHint}</SheetDescription>
      </SheetHeader>
      {panel === "settings" ? <>
        <label className="orbit-language">{t.language}
          <select value={ui.locale} onChange={e => api?.setLocale(e.target.value === "ko" ? "ko" : "en")}>
            <option value="en">English</option><option value="ko">한국어</option>
          </select>
        </label>
        {ui.auth?.required && <div className="orbit-provider">
          <div className="orbit-language">
            <strong>{t.access}</strong>
            {ui.auth.authenticated && <Button type="button" variant="outline" size="sm" disabled={disabled}
              onClick={() => void api?.signOut()}>{t.signOut}</Button>}
          </div>
          {ui.auth.authenticated
            ? <p>{t.signedInAs}{ui.auth.user ? " · " + ui.auth.user : ""}</p>
            : <form onSubmit={e => { e.preventDefault(); const form = e.currentTarget;
                void api?.signIn(String(new FormData(form).get("token") || "")); form.reset(); }}>
                <Input name="token" type="password" autoComplete="off" placeholder={t.accessToken} required />
                <Button disabled={ui.auth.busy} size="sm">{ui.auth.busy ? t.pending : t.signIn}</Button>
              </form>}
          {ui.auth.error && <p role="alert">{ui.auth.error}</p>}
        </div>}
        {api?.privateOrigin && !ui.server?.managed && <div className="orbit-provider">
          <label>{t.trustAddress}
            <input type="checkbox" checked={!!ui.trustPrivateHttp} disabled={disabled && !ui.reconnect}
              onChange={e => api.setPrivateAccess(e.target.checked)} />
          </label>
          <code>{api.privateOrigin}</code><p>{t.vpnHint}</p>
        </div>}
        <h3>{t.providers}</h3>
        {ui.server?.managed ? <p>{t.managed}</p> : external.map(p => {
          const status = ui.connections[p];
          const count = ui.models.filter(m => m.provider === p).length;
          return <div key={p} className="orbit-provider">
            <label><Mark id={p} />{names[p]}{count > 0 && <small>{count} {t.models}</small>}
              <input type="checkbox" checked={!!status?.enabled} disabled={authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === p)}
                onChange={e => api?.toggle(p, e.target.checked)} /></label>
            {status?.enabled && (!canEnterKey(ui.trustPrivateHttp) ? <p>{api?.privateOrigin ? t.trustFirst : t.secure}</p> : !count && <>
              {status.code ? <p><a href={status.url} target="_blank" rel="noreferrer">{status.url}</a> <DeviceCode code={status.code} t={t} /></p>
                : <form onSubmit={e => { e.preventDefault(); const form = e.currentTarget;
                  void api?.connect(p, String(new FormData(form).get("secret") || "")); form.reset(); }}>
                  {(p === "openai" || p === "nim") && <Input name="secret" type="password" autoComplete="off" placeholder={t.temporary} required />}
                  <Button disabled={status.busy} size="sm">{status.busy ? t.pending : p === "codex" || p === "copilot" ? t.login : t.connect}</Button>
                </form>}
              {status.error && <p role="alert">{status.error}</p>}
            </>)}
          </div>;
        })}
        <p>{t.safety}</p>{api?.localDevices && <p>{t.deviceStore}</p>}
      </> : <>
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
          if (await api?.open(id)) show(null); }}>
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
      </>}
      {ui.error && <p role="alert">{ui.error}</p>}
    </SheetContent>
  </Sheet>;
}
