"use client";

import {
  Activity, Check, ChevronDown, CircleOff, Copy as CopyIcon, FlaskConical, Gauge, GitFork, Pencil, Plus,
  Search, Server, Settings, ThumbsDown, ThumbsUp, Trash2,
} from "lucide-react";
import { Popover } from "radix-ui";
import { useEffect, useState } from "react";
import Image from "next/image";
import openai from "@lobehub/icons-static-svg/icons/openai.svg";
import anthropic from "@lobehub/icons-static-svg/icons/anthropic.svg";
import gemini from "@lobehub/icons-static-svg/icons/gemini-color.svg";
import codex from "@workbench/design-tokens/icons/codex-color.svg";
import nim from "@lobehub/icons-static-svg/icons/nvidia-color.svg";
import copilot from "@lobehub/icons-static-svg/icons/githubcopilot.svg";
import { canEnterKey, isTerminal, type Kind, type Run } from "@workbench/api-client";
import {
  apiGroups, authLocked, copyDeviceCode, defaultBaseUrls, discoveryChange, discoveryReset, groupedChoices, inference, names,
  providerMark, runMetaDetails, runModelMeta, runProviderMark, standaloneProviders,
  type DiscoveryChange, type DiscoverySettings, type External, type Model, type Personal, type PersonalState, type ProviderType,
  type RuntimeTestResult, type SavedProvider, type ServerProvider,
} from "@workbench/api-client/personal";
import { modeText, type Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

export type Panel = "settings" | "observe" | null;
export type Controls = { ui: PersonalState; api?: Personal; t: Copy; disabled: boolean; show: (panel: Panel, run?: Run) => void };

const marks: Record<External, typeof openai> = { openai, anthropic, gemini, codex, nim, copilot };

function Mark({ id }: { id: External | "fake" | "none" | "server" }) {
  if (id === "fake") return <FlaskConical />;
  if (id === "server") return <Server />;
  if (id === "none") return <CircleOff />;
  return <Image unoptimized className="provider-mark" src={marks[id]} alt="" width={20} height={20} />;
}

export function ModelPicker({ ui, api, t, disabled, show, kind }: Controls & {kind: Kind}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const grouped = groupedChoices(ui, kind, search);
  const hasOptions = grouped.standalone.length > 0 || grouped.groups.length > 0;
  const selected = ui.model;
  const label = selected.provider === "none" ? t.none : selected.provider === "server" ? t.server : selected.label;
  return <div className="model-picker">
    <Popover.Root open={open} onOpenChange={v => { setSearch(""); setOpen(v); }}>
      <Popover.Trigger asChild>
        <Button type="button" variant="outline" size="sm" disabled={disabled} aria-label={`${label} · ${t.choose}`}
          title={selected.provider === "none" ? label : `${label} · ${modeText(inference(ui, kind), t)}`}>
          <Mark id={providerMark(selected)} /><span>{label}</span><ChevronDown />
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="end" sideOffset={8} className="agent-menu" aria-label={t.choose}>
          <label><Search /><Input placeholder={t.search} value={search} onChange={e => setSearch(e.target.value)} /></label>
          <div className="model-list">
            {grouped.standalone.map(m => <Button key={`${m.provider}:${m.id}`} variant="ghost" type="button"
              aria-pressed={selected.provider === m.provider && selected.id === m.id}
              onClick={() => { if (api?.choose(m)) setOpen(false); }}>
              <Mark id={providerMark(m)} />
              <span>{m.provider === "none" ? t.none : m.provider === "server" ? t.server : m.label}
                {m.provider === "fake" && <small>{t.fake}</small>}
              </span>
              {selected.provider === m.provider && selected.id === m.id && <Check />}
            </Button>)}
            {grouped.groups.map(group => <div key={group.provider} className="model-group">
              <div className="model-group-head">
                <Mark id={group.mark} />
                <span>{group.label}</span>
              </div>
              {group.models.map(m => <Button key={`${m.provider}:${m.id}`} variant="ghost" type="button"
                aria-pressed={selected.provider === m.provider && selected.id === m.id}
                onClick={() => { if (api?.choose(m)) setOpen(false); }}>
                <span className="model-option-row">
                  <span className="model-option-name">{m.label}</span>
                  {m.id !== m.label && <small className="model-slug">{m.id}</small>}
                </span>
                {selected.provider === m.provider && selected.id === m.id && <Check />}
              </Button>)}
            </div>)}
            {!hasOptions && <p>{t.empty}</p>}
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
      <Popover.Content align="end" sideOffset={8} className="agent-menu effort-menu" aria-label={t.effort}>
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
  const { t, ui, api, disabled, show } = controls;
  const rating = ui.ratings[run.id];
  const providerIcon = runProviderMark(run, ui.savedProviders);
  const meta = runModelMeta(run, ui.savedProviders);
  const details = runMetaDetails(run, ui.savedProviders);
  if (!isTerminal(run.status)) return null;
  return <div className="agent-actions agent-action-enter">
    {[1, 0].map(v => <Button key={v} variant="ghost" size="icon-sm" aria-pressed={rating?.value === v}
      disabled={!!ui.pending} aria-label={v ? t.good : t.bad} title={v ? t.good : t.bad}
      onClick={() => api?.rate(run.id, v)}>{v ? <ThumbsUp /> : <ThumbsDown />}</Button>)}
    <Button variant="ghost" size="icon-sm" title={t.inspect} aria-label={t.inspect} onClick={() => show("observe", run)}><Activity /></Button>
    {ui.server?.persistent && (
      <Button variant="ghost" size="icon-sm" title={t.forkFromHere} aria-label={t.forkFromHere} disabled={disabled}
        onClick={() => { void api?.forkSession(run.thread_id, run.id); }}><GitFork /></Button>
    )}
    {meta && (
      <button type="button" className="agent-meta-trigger" onClick={() => show("observe", run)}>
        {providerIcon && <Mark id={providerIcon} />}
        <span>{meta}</span>
        <dl className="agent-meta-tip" role="tooltip">
          {details.provider && <><dt>{t.providers}</dt><dd>{details.provider}</dd></>}
          {details.model && <><dt>{t.model}</dt><dd>{details.model}{details.effort ? ` (${details.effort})` : ""}</dd></>}
          {details.latency && <><dt>{t.latency}</dt><dd>{details.latency}</dd></>}
          {details.ttft && <><dt>{t.ttft}</dt><dd>{details.ttft}</dd></>}
          {details.tps && <><dt>{t.speed}</dt><dd>{details.tps}</dd></>}
          {details.tokens && <><dt>{t.totalTokens}</dt><dd>{details.tokens}</dd></>}
          {details.calls && <><dt>{t.calls}</dt><dd>{details.calls}</dd></>}
          {details.checkpoint && <><dt>{t.checkpoint}</dt><dd>{details.checkpoint}</dd></>}
        </dl>
      </button>
    )}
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

function suggestedName(savedProviders: readonly SavedProvider[], type: ProviderType) {
  const base = names[type];
  const existing = new Set(savedProviders.map(item => item.name.toLowerCase()));
  if (!existing.has(base.toLowerCase())) return base;
  for (let i = 2; i < 100; i++) {
    const candidate = `${base} ${i}`;
    if (!existing.has(candidate.toLowerCase())) return candidate;
  }
  return base;
}

type DiscoveryDraft = { enabled: boolean; text: string };
const draftOf = (item: DiscoverySettings): DiscoveryDraft => ({ enabled: item.discovery_enabled, text: item.models.join("\n") });

function DiscoveryFields({ draft, onChange, t }: { draft: DiscoveryDraft; onChange: (draft: DiscoveryDraft) => void; t: Copy }) {
  return <>
    <label className="agent-provider-discovery">
      <input type="checkbox" checked={draft.enabled} onChange={e => onChange({ ...draft, enabled: e.target.checked })} />
      {t.discoveryToggle}
    </label>
    <label className="agent-provider-added">
      <span>{t.addedModels}</span>
      <Textarea rows={3} spellCheck={false} value={draft.text} placeholder={t.addedModelsHint}
        onChange={e => onChange({ ...draft, text: e.target.value })} />
    </label>
  </>;
}

function ServerProviderItem({ item, ui, api, t }: { item: ServerProvider } & Pick<Controls, "ui" | "api" | "t">) {
  const [draft, setDraft] = useState<DiscoveryDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const settings: DiscoverySettings = { discovery_enabled: item.discovery !== "off", models: item.added };
  const toggle = () => { setError(""); setDraft(draft ? null : draftOf(settings)); };
  const save = async (change: DiscoveryChange) => {
    if (!api) return;
    setBusy(true);
    setError("");
    const result = Object.keys(change).length ? await api.saveDiscovery(item.id, change) : { ok: true };
    setBusy(false);
    if (result.ok) setDraft(null);
    else setError(result.error || "Failed to update provider.");
  };
  return <div className="agent-provider-item">
    <div className="agent-provider-item-row">
      <Mark id={item.mark} />
      <span className="agent-provider-item-name">{item.name}</span>
      <small>{item.models} {t.models}</small>
      <div className="agent-provider-item-actions">
        <Button type="button" variant="ghost" size="icon-sm" aria-label={`${t.editProvider} (${item.name})`}
          title={t.editProvider} aria-expanded={!!draft} disabled={authLocked(ui)} onClick={toggle}><Pencil /></Button>
      </div>
    </div>
    {item.discovery === "failed" && <p role="alert">{t.discoveryFailed}</p>}
    {item.discovery === "off" && <p>{t.discoveryOff}</p>}
    {draft && <form className="agent-provider-form"
      onSubmit={e => { e.preventDefault(); void save(discoveryChange(settings, draft.enabled, draft.text)); }}>
      <DiscoveryFields draft={draft} onChange={setDraft} t={t} />
      {error && <p role="alert">{error}</p>}
      <div className="agent-provider-form-actions">
        {item.customized && <Button type="button" variant="ghost" size="sm" disabled={busy}
          onClick={() => void save(discoveryReset)}>{t.discoveryReset}</Button>}
        <Button type="button" variant="ghost" size="sm" onClick={toggle}>{t.cancelEdit}</Button>
        <Button type="submit" size="sm" disabled={busy}>{busy ? t.pending : t.save}</Button>
      </div>
    </form>}
  </div>;
}

export function ModelSettings({ ui, api, t, disabled }: Controls) {
  const [addOpen, setAddOpen] = useState(false);
  const [addType, setAddType] = useState<ProviderType>("openai");
  const [addName, setAddName] = useState("");
  const [addBaseUrl, setAddBaseUrl] = useState("");
  const [addKey, setAddKey] = useState("");
  const [addBusy, setAddBusy] = useState(false);
  const [addError, setAddError] = useState("");

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editBaseUrl, setEditBaseUrl] = useState("");
  const [editKey, setEditKey] = useState("");
  const [editDiscovery, setEditDiscovery] = useState<DiscoveryDraft>({ enabled: true, text: "" });
  const [editBusy, setEditBusy] = useState(false);
  const [editError, setEditError] = useState("");

  const openAdd = (type: ProviderType = "openai") => {
    setAddType(type);
    setAddName(suggestedName(ui.savedProviders, type));
    setAddBaseUrl("");
    setAddKey("");
    setAddError("");
    setAddOpen(true);
  };

  const onTypeChange = (next: ProviderType) => {
    const prevDefault = suggestedName(ui.savedProviders, addType);
    setAddType(next);
    if (!addName.trim() || addName === prevDefault) {
      setAddName(suggestedName(ui.savedProviders, next));
    }
  };

  const submitAdd = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!api) return;
    setAddBusy(true);
    setAddError("");
    const result = await api.addProvider({
      type: addType,
      name: addName,
      api_key: addKey,
      base_url: addBaseUrl || undefined,
    });
    setAddBusy(false);
    if (result.ok) {
      setAddOpen(false);
      setAddKey("");
    } else {
      setAddError(result.error || "Failed to add provider.");
    }
  };

  const startEdit = (item: SavedProvider) => {
    setEditingId(item.id);
    setEditName(item.name);
    setEditBaseUrl(item.base_url === defaultBaseUrls[item.type] ? "" : item.base_url);
    setEditKey("");
    setEditDiscovery(draftOf(item));
    setEditError("");
  };

  const submitEdit = async (item: SavedProvider, reset = false) => {
    if (!api) return;
    setEditBusy(true);
    setEditError("");
    const result = await api.updateProvider(item.id, reset ? discoveryReset : {
      name: editName,
      base_url: editBaseUrl,
      ...(editKey.trim() ? { api_key: editKey } : {}),
      ...discoveryChange(item, editDiscovery.enabled, editDiscovery.text),
    });
    setEditBusy(false);
    if (result.ok) {
      setEditingId(null);
      setEditKey("");
    } else {
      setEditError(result.error || "Failed to update provider.");
    }
  };

  const [runtimeMode, setRuntimeMode] = useState<"local" | "remote">(
    ui.runtime?.mode ?? (ui.server?.managed ? "remote" : "local"),
  );
  const [runtimeUrl, setRuntimeUrl] = useState(ui.runtime?.remote_url || "http://127.0.0.1:2026");
  const [runtimeKey, setRuntimeKey] = useState("");
  const [runtimeTesting, setRuntimeTesting] = useState(false);
  const [runtimeApplying, setRuntimeApplying] = useState(false);
  const [runtimeTest, setRuntimeTest] = useState<RuntimeTestResult | null>(null);
  const [runtimeFeedback, setRuntimeFeedback] = useState<{ status: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    if (!ui.runtime) return;
    setRuntimeMode(ui.runtime.mode);
    if (ui.runtime.remote_url) setRuntimeUrl(ui.runtime.remote_url);
  }, [ui.runtime?.mode, ui.runtime?.remote_url]);

  const allowLocalRuntime = ui.runtime?.capabilities.allow_local_runtime ?? true;
  const allowRemoteSwitch = ui.runtime?.capabilities.allow_remote_switch ?? true;
  const detectedAegraVersion = runtimeTest?.version || ui.runtime?.remote_version || ui.server?.remote_version || null;
  const remoteLabel = detectedAegraVersion
    ? `${t.runtimeRemote} (Aegra v${detectedAegraVersion})`
    : `${t.runtimeRemote} (Aegra)`;

  const runRuntimeTest = async () => {
    if (!api) return;
    setRuntimeTesting(true);
    setRuntimeFeedback(null);
    const res = await api.testRuntime(
      runtimeUrl,
      runtimeKey.trim() ? runtimeKey.trim() : undefined,
    );
    setRuntimeTesting(false);
    if (res.ok && res.result) {
      setRuntimeTest(res.result);
      if (res.result.connected) {
        const ver = res.result.version ? `Aegra v${res.result.version}` : "Aegra";
        const ms = res.result.latency_ms != null ? ` · ${Math.round(res.result.latency_ms)}ms` : "";
        const prov = res.result.provider_count != null ? ` · ${res.result.provider_count} ${t.runtimeProvidersCount}` : "";
        setRuntimeFeedback({ status: "ok", text: `${t.runtimeConnectedLabel} (${ver}${ms}${prov})` });
      } else {
        setRuntimeFeedback({ status: "error", text: res.result.error || t.runtimeDisconnectedLabel });
      }
    } else {
      setRuntimeFeedback({ status: "error", text: res.error || t.runtimeDisconnectedLabel });
    }
  };

  const applyRuntime = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!api) return;
    setRuntimeApplying(true);
    setRuntimeFeedback(null);
    const res = await api.switchRuntime({
      mode: runtimeMode,
      ...(runtimeMode === "remote"
        ? {
            remote_url: runtimeUrl.trim(),
            ...(runtimeKey.trim() ? { remote_api_key: runtimeKey.trim() } : {}),
          }
        : {}),
    });
    setRuntimeApplying(false);
    if (res.ok) {
      setRuntimeKey("");
      setRuntimeFeedback({ status: "ok", text: t.runtimeApplied });
    } else {
      setRuntimeFeedback({ status: "error", text: res.error || "Failed to switch runtime." });
    }
  };

  return <div className="agent-settings-page">
      <header className="agent-settings-head">
        <h2>{t.settings}</h2>
        <p>{t.settingsHint}</p>
      </header>
      <label className="agent-language">{t.language}
          <select value={ui.locale} onChange={e => api?.setLocale(e.target.value === "ko" ? "ko" : "en")}>
            <option value="en">English</option><option value="ko">한국어</option>
          </select>
        </label>
        {ui.auth?.required && <div className="agent-provider">
          <div className="agent-language">
            <strong>{t.access}</strong>
            <Button type="button" variant="outline" size="sm" disabled={disabled}
              onClick={() => void api?.signOut()}>{t.signOut}</Button>
          </div>
          <p>{t.signedInAs}{ui.auth.user ? " · " + ui.auth.user : ""}</p>
        </div>}

        <section className="agent-runtime-card" aria-label={t.runtimeConnection}>
          <div className="agent-runtime-head">
            <h3>{t.runtimeConnection}</h3>
            <span
              className="agent-runtime-badge"
              data-status={ui.runtime?.mode === "remote" ? (ui.runtime?.remote_connected ? "online" : "offline") : "online"}
            >
              {ui.runtime?.mode === "remote"
                ? `${t.runtimeRemote} · ${ui.runtime?.remote_connected ? t.runtimeConnectedLabel : t.runtimeDisconnectedLabel}`
                : t.runtimeLocal}
            </span>
          </div>
          <div className="agent-runtime-modes" role="group" aria-label={t.runtimeConnection}>
            <button
              type="button"
              className="agent-runtime-mode"
              aria-pressed={runtimeMode === "local"}
              disabled={!allowLocalRuntime || authLocked(ui)}
              onClick={() => { setRuntimeMode("local"); setRuntimeFeedback(null); }}
            >
              <strong>{t.runtimeLocal}</strong>
              <small>{t.runtimeLocalDesc}</small>
            </button>
            <button
              type="button"
              className="agent-runtime-mode"
              aria-pressed={runtimeMode === "remote"}
              disabled={authLocked(ui)}
              onClick={() => { setRuntimeMode("remote"); setRuntimeFeedback(null); }}
            >
              <strong>{remoteLabel}</strong>
              <small>{runtimeUrl || "http://127.0.0.1:2026"}</small>
            </button>
          </div>
          {!allowLocalRuntime && <p className="agent-runtime-status">{t.runtimeCloudLocked}</p>}
          {runtimeMode === "remote" ? (
            <form className="agent-runtime-form" onSubmit={e => void applyRuntime(e)}>
              <Input
                value={runtimeUrl}
                onChange={e => setRuntimeUrl(e.target.value)}
                placeholder={t.runtimeRemoteUrl}
                aria-label={t.runtimeRemoteUrl}
                disabled={!allowRemoteSwitch || authLocked(ui)}
                required
              />
              <Input
                type="password"
                autoComplete="off"
                value={runtimeKey}
                onChange={e => setRuntimeKey(e.target.value)}
                placeholder={ui.runtime?.has_remote_api_key ? t.runtimeApiKeySaved : t.runtimeApiKey}
                aria-label={t.runtimeApiKey}
                disabled={!allowRemoteSwitch || authLocked(ui)}
              />
              {runtimeFeedback && (
                <p className="agent-runtime-status" data-status={runtimeFeedback.status} role="status">
                  {runtimeFeedback.text}
                </p>
              )}
              <div className="agent-runtime-actions">
                <Button type="button" variant="outline" size="sm" disabled={runtimeTesting || authLocked(ui)}
                  onClick={() => void runRuntimeTest()}>
                  {runtimeTesting ? t.runtimeTesting : t.runtimeTest}
                </Button>
                <Button type="submit" size="sm" disabled={runtimeApplying || authLocked(ui)}>
                  {runtimeApplying ? t.runtimeApplying : t.runtimeApply}
                </Button>
              </div>
            </form>
          ) : (
            <div className="agent-runtime-actions">
              {runtimeFeedback && (
                <p className="agent-runtime-status" data-status={runtimeFeedback.status} role="status">
                  {runtimeFeedback.text}
                </p>
              )}
              {ui.runtime?.mode !== "local" && (
                <Button type="button" size="sm" disabled={runtimeApplying || !allowLocalRuntime || authLocked(ui)}
                  onClick={() => void applyRuntime()}>
                  {runtimeApplying ? t.runtimeApplying : t.runtimeApply}
                </Button>
              )}
            </div>
          )}
        </section>

        <div className="agent-providers-head">
          <h3>{t.providers}</h3>
          {!ui.server?.managed && (
            <Button type="button" variant="ghost" size="icon-sm" aria-label={t.addProvider} title={t.addProvider}
              disabled={authLocked(ui)} onClick={() => addOpen ? setAddOpen(false) : openAdd()}>
              <Plus />
            </Button>
          )}
        </div>
        {ui.server?.managed ? <>
          <p>{t.managed}</p>
          {!!ui.serverProviders?.length && <div className="agent-provider-items">
            {ui.serverProviders.map(item => <ServerProviderItem key={item.id} item={item} ui={ui} api={api} t={t} />)}
          </div>}
        </> : <>
          {addOpen && (
            <form className="agent-provider-form" onSubmit={submitAdd}>
              <select aria-label={t.providerType} value={addType}
                onChange={e => onTypeChange(e.target.value as ProviderType)}>
                {apiGroups.map(group => <option key={group} value={group}>{names[group]}</option>)}
              </select>
              <Input value={addName} onChange={e => setAddName(e.target.value)}
                placeholder={t.providerNameHint} aria-label={t.providerName} required />
              <Input type="password" autoComplete="off" value={addKey} onChange={e => setAddKey(e.target.value)}
                placeholder={t.apiKey} aria-label={t.apiKey} required />
              <Input value={addBaseUrl} onChange={e => setAddBaseUrl(e.target.value)}
                placeholder={defaultBaseUrls[addType]} aria-label={t.baseUrl} />
              {addError && <p role="alert">{addError}</p>}
              <div className="agent-provider-form-actions">
                <Button type="button" variant="ghost" size="sm" onClick={() => setAddOpen(false)}>{t.cancelEdit}</Button>
                <Button type="submit" size="sm" disabled={addBusy}>{addBusy ? t.pending : t.save}</Button>
              </div>
            </form>
          )}

          {apiGroups.map(group => {
            const items = ui.savedProviders.filter(item => item.type === group);
            return <div key={group} className="agent-provider-group">
              <div className="agent-provider-group-head">
                <Mark id={group} />
                <span>{names[group]}</span>
                <Button type="button" variant="ghost" size="icon-sm" aria-label={`${t.addProvider} (${names[group]})`}
                  title={t.addProvider} disabled={authLocked(ui)} onClick={() => openAdd(group)}>
                  <Plus />
                </Button>
              </div>
              {!items.length ? <p className="agent-provider-empty">{t.noGroupProviders}</p> : (
                <div className="agent-provider-items">
                  {items.map(item => {
                    const count = ui.models.filter(m => m.provider === item.id).length;
                    const status = ui.connections[item.id];
                    return <div key={item.id} className="agent-provider-item">
                      <div className="agent-provider-item-row">
                        <label>
                          <input type="checkbox" checked={item.enabled}
                            disabled={authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === item.id)}
                            onChange={e => void api?.toggleSaved(item.id, e.target.checked)} />
                          <span className="agent-provider-item-name">{item.name}</span>
                          {status?.busy ? <small>{t.pending}</small> : count > 0 && <small>{count} {t.models}</small>}
                        </label>
                        <div className="agent-provider-item-actions">
                          <Button type="button" variant="ghost" size="icon-sm" aria-label={t.editProvider}
                            title={t.editProvider} disabled={authLocked(ui)}
                            onClick={() => editingId === item.id ? setEditingId(null) : startEdit(item)}>
                            <Pencil />
                          </Button>
                          <Button type="button" variant="ghost" size="icon-sm" aria-label={t.deleteProvider}
                            title={t.deleteProvider}
                            disabled={authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === item.id)}
                            onClick={() => void api?.deleteProvider(item.id)}>
                            <Trash2 />
                          </Button>
                        </div>
                      </div>
                      {status?.error && <p role="alert">{status.error}</p>}
                      {editingId === item.id && (
                        <form className="agent-provider-form" onSubmit={e => { e.preventDefault(); void submitEdit(item); }}>
                          <Input value={editName} onChange={e => setEditName(e.target.value)}
                            placeholder={t.providerName} aria-label={t.providerName} required />
                          <Input type="password" autoComplete="off" value={editKey} onChange={e => setEditKey(e.target.value)}
                            placeholder={t.apiKeyOptional} aria-label={t.apiKey} />
                          <Input value={editBaseUrl} onChange={e => setEditBaseUrl(e.target.value)}
                            placeholder={defaultBaseUrls[item.type]} aria-label={t.baseUrl} />
                          <DiscoveryFields draft={editDiscovery} onChange={setEditDiscovery} t={t} />
                          {editError && <p role="alert">{editError}</p>}
                          <div className="agent-provider-form-actions">
                            {item.customized && <Button type="button" variant="ghost" size="sm" disabled={editBusy}
                              onClick={() => void submitEdit(item, true)}>{t.discoveryReset}</Button>}
                            <Button type="button" variant="ghost" size="sm" onClick={() => setEditingId(null)}>{t.cancelEdit}</Button>
                            <Button type="submit" size="sm" disabled={editBusy}>{editBusy ? t.pending : t.save}</Button>
                          </div>
                        </form>
                      )}
                    </div>;
                  })}
                </div>
              )}
            </div>;
          })}

          {standaloneProviders.map(p => {
            const status = ui.connections[p];
            const count = ui.models.filter(m => m.provider === p).length;
            return <div key={p} className="agent-provider">
              <label><Mark id={p} />{names[p]}{count > 0 && <small>{count} {t.models}</small>}
                <input type="checkbox" checked={!!status?.enabled} disabled={authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === p)}
                  onChange={e => api?.toggle(p, e.target.checked)} /></label>
              {status?.enabled && (!canEnterKey(ui.trustPrivateHttp) ? <p>{t.secure}</p> : !count && <>
                {status.code ? <p><a href={status.url} target="_blank" rel="noreferrer">{status.url}</a> <DeviceCode code={status.code} t={t} /></p>
                  : <form onSubmit={e => { e.preventDefault(); const form = e.currentTarget;
                    void api?.connect(p, String(new FormData(form).get("secret") || "")); form.reset(); }}>
                    {p === "nim" && <Input name="secret" type="password" autoComplete="off" placeholder={t.temporary} required />}
                    <Button disabled={status.busy} size="sm">{status.busy ? t.pending : p === "codex" || p === "copilot" ? t.login : t.connect}</Button>
                  </form>}
                {status.error && <p role="alert">{status.error}</p>}
              </>)}
            </div>;
          })}
          <p>{t.savedStoreHint}</p><p>{t.safety}</p>
        </>}
        {api?.localDevices && <p>{t.deviceStore}</p>}
      {ui.error && <p role="alert">{ui.error}</p>}
  </div>;
}
