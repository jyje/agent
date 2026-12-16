"use client";

import { Activity, Copy as CopyIcon, Check, ChevronDown, CircleOff, FlaskConical, Gauge, Search, Server, Settings, ThumbsDown, ThumbsUp } from "lucide-react";
import { Popover } from "radix-ui";
import { useState } from "react";
import Image from "next/image";
import openai from "@lobehub/icons-static-svg/icons/openai.svg";
import codex from "@lobehub/icons-static-svg/icons/codex-color.svg";
import nim from "@lobehub/icons-static-svg/icons/nvidia-color.svg";
import anthropic from "@lobehub/icons-static-svg/icons/anthropic.svg";
import copilot from "@lobehub/icons-static-svg/icons/copilot-color.svg";
import { canEnterKey, isTerminal, type Kind, type ModelChoice, type Run } from "@workbench/api-client";
import { authLocked, copyDeviceCode, inference, choices, external, names, type Personal, type PersonalState } from "@workbench/api-client/personal";
import { modeText, type Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";

export type Panel = "settings" | "observe" | null;
export type Controls = { ui: PersonalState; api?: Personal; t: Copy; disabled: boolean; show: (panel: Panel, run?: Run) => void };

const marks = { openai, anthropic, codex, nim, copilot };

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
        <Button type="button" variant="outline" size="sm" disabled={disabled} aria-label={t.choose}
          title={selected.provider === "none" ? label : `${label} · ${modeText(inference(ui, kind), t)}`}>
          <Mark id={selected.provider} /><span>{label}</span><ChevronDown />
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="end" sideOffset={8} className="orbit-menu" aria-label={t.choose}>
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
          <small>{selected.provider !== "none" && <>{modeText(inference(ui, kind), t)} · </>}{t.newThread}</small>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  </div>;
}

// Reasoning effort levels come from the selected model's profile. Models without one keep the menu disabled.
export function EffortPicker({ ui, api, t, disabled }: Controls) {
  const [open, setOpen] = useState(false);
  const levels = ui.efforts ?? [];
  const label = (level: string) => level ? t.efforts[level] ?? level : t.effortDefault;
  return <Popover.Root open={open} onOpenChange={setOpen}>
    <Popover.Trigger asChild>
      <Button type="button" variant="outline" size="sm" className="effort-picker" disabled={disabled || !levels.length}
        aria-label={`${t.effort}: ${label(ui.effort ?? "")}`} title={levels.length ? t.effort : t.noEffort}>
        <Gauge /><span>{label(ui.effort ?? "")}</span><ChevronDown />
      </Button>
    </Popover.Trigger>
    <Popover.Portal>
      <Popover.Content align="end" sideOffset={8} className="orbit-menu effort-menu" aria-label={t.effort}>
        <strong>{t.effort}</strong>
        <div className="model-list">
          {["", ...levels].map(level => <Button key={level || "default"} type="button" variant="ghost"
            aria-pressed={(ui.effort ?? "") === level} onClick={() => { api?.setEffort(level); setOpen(false); }}>
            <span>{label(level)}</span>{(ui.effort ?? "") === level && <Check />}
          </Button>)}
        </div>
      </Popover.Content>
    </Popover.Portal>
  </Popover.Root>;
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

export function ModelSettings({ ui, api, t, disabled, show, open }: Controls & { open: boolean }) {
  return <Sheet open={open} onOpenChange={next => { if (!next) show(null); }}>
    <SheetContent className="orbit-sheet">
      <SheetHeader>
        <SheetTitle>{t.settings}</SheetTitle>
        <SheetDescription>{t.settingsHint}</SheetDescription>
      </SheetHeader>
      {open && <>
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
        <h3>{t.providers}</h3>
        {ui.server?.managed ? <p>{t.managed}</p> : external.map(p => {
          const status = ui.connections[p];
          const count = ui.models.filter(m => m.provider === p).length;
          return <div key={p} className="orbit-provider">
            <label><Mark id={p} />{names[p]}{count > 0 && <small>{count} {t.models}</small>}
              <input type="checkbox" checked={!!status?.enabled} disabled={authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === p)}
                onChange={e => api?.toggle(p, e.target.checked)} /></label>
            {status?.enabled && (!canEnterKey(ui.trustPrivateHttp) ? <p>{t.secure}</p> : !count && <>
              {status.code ? <p><a href={status.url} target="_blank" rel="noreferrer">{status.url}</a> <DeviceCode code={status.code} t={t} /></p>
                : <form onSubmit={e => { e.preventDefault(); const form = e.currentTarget;
                  void api?.connect(p, String(new FormData(form).get("secret") || "")); form.reset(); }}>
                  {(p === "openai" || p === "anthropic" || p === "nim") && <Input name="secret" type="password" autoComplete="off" placeholder={t.temporary} required />}
                  <Button disabled={status.busy} size="sm">{status.busy ? t.pending : p === "codex" || p === "copilot" ? t.login : t.connect}</Button>
                </form>}
              {status.error && <p role="alert">{status.error}</p>}
            </>)}
          </div>;
        })}
        <p>{t.safety}</p>{api?.localDevices && <p>{t.deviceStore}</p>}
      </>}
      {ui.error && <p role="alert">{ui.error}</p>}
    </SheetContent>
  </Sheet>;
}
