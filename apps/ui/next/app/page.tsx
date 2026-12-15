"use client";

import { PanelLeft, Keyboard, Settings, Activity, ListChecks, WholeWord, GitBranch, LayoutGrid, Plus, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { type Run, isTerminal, latestTaskRun, type Kind, type WorkbenchState } from "@workbench/api-client";
import { chatSuggestions, workspaceModes } from "@workbench/design-tokens/workspace";
import { PipelineProgress, RunConversation, RunFeedback, RunStatus } from "@/components/agent/run-presentation";
import { reconnectNotice, reconnecting, inference, createPersonal, defaults, type Personal } from "@workbench/api-client/personal";
import { copy, exampleHint } from "@workbench/design-tokens/locale";
import { ModelSettings, type Panel } from "@/components/agent/model-settings";
import { WorkbenchCopy } from "@/components/agent/copy";
import { ChatWorkflow } from "@/components/agent/chat-workflow";
import { PromptInput } from "@/components/agent/prompt-input";
import { Button } from "@/components/ui/button";

const suggestionIcons = [Sparkles, GitBranch, ListChecks, WholeWord];

const modes = [
  { kind: "chat", icon: Sparkles },
  { kind: "pipeline", icon: GitBranch },
] as const;

export default function Page() {
  const [state, setState] = useState<WorkbenchState>({ history: [], busy: false, connected: true, error: "" });
  const controller = useRef<Personal | undefined>(undefined);
  const [rail, setRail] = useState(true);
  const [kind, setKind] = useState<Kind>("chat");
  const [prompt, setPrompt] = useState("");
  const [ui, setUi] = useState(defaults);
  const [panel, setPanel] = useState<Panel>(null);
  const [inspectId, setInspectId] = useState("");
  const t = copy(ui.locale, "next");
  useEffect(() => { document.documentElement.lang = ui.locale; }, [ui.locale]);
  const { run, history, busy, connected, error } = state;
  const active = !!run && !isTerminal(run.status);
  const timeline = (run ? [...history, run] : history).filter(item => item.kind === kind);
  const taskRun = latestTaskRun(timeline);
  const currentRun = run?.kind === kind ? run : undefined;
  const mode = workspaceModes[kind];
  const ModeIcon = kind === "chat" ? Sparkles : GitBranch;
  const composer = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    setRail(!matchMedia("(max-width: 760px)").matches);
    const workbench = createPersonal("/api", setState, setUi);
    controller.current = workbench;
    return () => workbench.close();
  }, []);

  useEffect(() => {
    if (run) setKind(run.kind);
  }, [run?.id, run?.kind]);

  function show(next: Panel, item = currentRun) {
    setPanel(next);
    if (next === "observe" && item) {
      setInspectId(item.id);
    }
  }
  const controls = { ui, api: controller.current, t, disabled: busy || active, show };

  async function send() {
    if (await controller.current?.start(kind, prompt)) setPrompt("");
  }

  return (
    <WorkbenchCopy.Provider value={t}>
    <main className="workbench" data-rail={rail}>
      <aside id="navigation" inert={!rail} className="workbench-rail flex flex-col gap-3 px-4 py-3 min-[761px]:gap-5 min-[761px]:px-5 min-[761px]:py-6">
        <div className="flex items-center justify-between gap-3 min-[761px]:contents">
          <h1 className="workbench-brand">
            <span className="workbench-logo" aria-hidden="true" /> Agent Orbit
          </h1>
          <Button variant="outline" size="sm" className="workbench-new" disabled={busy || active}
            onClick={() => { controller.current?.reset(); setPrompt(""); }}>
            <Plus /> {t.newSession}
          </Button>
        </div>
        <div className="workbench-nav" role="group" aria-label="Runtime">
          {modes.map(({ kind: target, icon: Icon }) => (
            <Button key={target} variant="ghost" aria-pressed={kind === target}
              className="workbench-mode" disabled={active || busy} onClick={() => {
                if (target === "chat" && ui.model.provider === "none") controller.current?.choose(defaults.model);
                setKind(target);
              }}>
              <Icon /> {t[target]}
            </Button>
          ))}
        </div>
        <Button asChild variant="ghost" className="workbench-mode">
          <Link href="/gallery"><LayoutGrid /> {t.gallery}</Link>
        </Button>
        <nav className="orbit-history">
          {!!ui.sessions.length && <h3>{t.recent}</h3>}
          {ui.sessions.map(session => <Button key={session.id} variant="ghost" title={session.title}
            data-status={session.status}
            aria-current={session.id === currentRun?.thread_id} disabled={busy || active}
            onClick={() => { setPrompt(""); void controller.current?.open(session.id); }}>
            <span>{session.title}</span><small>{session.runs.length}</small>
          </Button>)}
        </nav>
        <div className="orbit-bottom">
          <Button variant="ghost" className="workbench-mode" onClick={() => show("observe")}><Activity />{t.observe}</Button>
          <Button variant="ghost" className="workbench-mode" onClick={() => show("settings")}><Settings />{t.settings}</Button>
        </div>
      </aside>
      <ModelSettings timeline={timeline} {...controls} panel={panel} run={timeline.find(r => r.id === inspectId)} />

      <section className="workbench-column">
        <header className="workbench-top">
          <Button variant="ghost" size="icon" aria-label={t.toggle} aria-expanded={rail}
            aria-controls="navigation" onClick={() => setRail(!rail)}><PanelLeft /></Button>
          <div className="workbench-current"><ModeIcon aria-hidden="true" /> {t[kind]}</div>
          {currentRun && <RunStatus t={t} status={currentRun.status} />}
          <Button variant="ghost" size="icon" aria-label={t.shortcuts} popoverTarget="shortcuts"><Keyboard /></Button>
          <div id="shortcuts" popover="auto" className="workbench-keys">
            <strong>{t.shortcuts}</strong>
            <p>{t.sendKey} <kbd>Enter</kbd></p>
            <p>{t.newline} <kbd>Shift + Enter</kbd></p>
          </div>
        </header>
        <div className="workbench-body" data-mode={kind}>
          <div className="workbench-flow" data-empty={!timeline.length}>
            {kind === "chat" && <ChatWorkflow run={taskRun} />}
            <div className="min-h-0 flex-1">
              {timeline.length === 0 ? (
                <div className="workbench-empty">
                  <div className="workbench-welcome">
                    <span className="workbench-orbit" aria-hidden="true">
                      {Array.from({ length: 36 }, (_, index) => <i key={index} style={{ transform: `rotate(${index * 5}deg)` }} />)}
                    </span>
                    <h2 className="workbench-heading">{kind === "chat" ? t.welcome : t.workflowTitle}</h2>
                  </div>
                </div>
              ) : (
                <RunConversation controls={controls} items={timeline} busy={busy} onDecide={value => controller.current?.decide(value)} />
              )}
            </div>
            <footer className="mx-auto w-full max-w-3xl px-5 pb-4 sm:px-8 sm:pb-6">
              <div className="mb-2 grid gap-2 empty:hidden">
                {reconnecting(ui) && <p role="status" className="text-muted-foreground text-sm">{t.pending}</p>}
                <RunFeedback error={error || ui.error || reconnectNotice(ui, t)} reconnecting={!connected && active} />
              </div>
              <PromptInput controls={controls} kind={kind} value={prompt} onChange={setPrompt} onSubmit={send}
                busy={busy} active={active} textareaRef={composer} onCancel={() => controller.current?.cancel()} />
              {!timeline.length && <div className="workbench-suggestions">
                {kind === "chat" ? chatSuggestions.map(({ label, prompt }, index) => {
                  const Icon = suggestionIcons[index];
                  return <Button key={label} variant="outline" size="sm"
                    onClick={() => { setPrompt(prompt); composer.current?.focus(); }}><Icon />{t.suggestions[index]}<small>{exampleHint(inference(ui, kind), t)}</small></Button>;
                }) : <Button variant="outline" size="sm"
                  onClick={() => { setPrompt(mode.sample); composer.current?.focus(); }}><GitBranch />{t.cleanup}<small>{exampleHint(inference(ui, kind), t)}</small></Button>}
              </div>}
            </footer>

          </div>
          {kind === "pipeline" && (
            <aside className="workbench-steps">
              <PipelineProgress t={t} run={currentRun} />
            </aside>
          )}
        </div>
      </section>
    </main>
    </WorkbenchCopy.Provider>
  );
}
