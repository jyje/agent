"use client";

import { PanelLeft, Keyboard, Settings, Activity, ListChecks, WholeWord, GitBranch, LayoutGrid, Plus, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { type Run, isTerminal, latestTaskRun, type Kind, type WorkbenchState } from "@workbench/api-client";
import { chatSuggestions, pushWorkbenchView, workbenchView, workspaceModes, type WorkbenchView } from "@workbench/design-tokens/workspace";
import { PipelineProgress, RunConversation, RunFeedback, RunStatus } from "@/components/agent/run-presentation";
import { reconnectNotice, reconnecting, inference, createPersonal, defaults, type Personal } from "@workbench/api-client/personal";
import { copy, exampleHint } from "@workbench/design-tokens/locale";
import { ModelSettings, type Panel } from "@/components/agent/model-settings";
import { Observability } from "@/components/agent/observability";
import { Gallery } from "@/app/gallery/gallery";
import { WorkbenchCopy } from "@/components/agent/copy";
import { ChatWorkflow } from "@/components/agent/chat-workflow";
import { PromptInput } from "@/components/agent/prompt-input";
import { Button } from "@/components/ui/button";

const suggestionIcons = [Sparkles, GitBranch, ListChecks, WholeWord];

const viewIcons = { chat: Sparkles, pipeline: GitBranch, observe: Activity, gallery: LayoutGrid } as const;

// Every sidebar view renders in the main column, so the sidebar stays in place.
export function Workbench({ initialView = "chat" }: { initialView?: WorkbenchView }) {
  const [state, setState] = useState<WorkbenchState>({ history: [], busy: false, connected: true, error: "" });
  const controller = useRef<Personal | undefined>(undefined);
  // Read the newest run right after an awaited open, before React re-renders.
  const latest = useRef<WorkbenchState | undefined>(undefined);
  const [rail, setRail] = useState(true);
  const [kind, setKind] = useState<Kind>("chat");
  const [prompt, setPrompt] = useState("");
  const [ui, setUi] = useState(defaults);
  const [settings, setSettings] = useState(false);
  const [view, setView] = useState<WorkbenchView>(initialView);
  const [inspectId, setInspectId] = useState("");
  const t = copy(ui.locale, "next");
  useEffect(() => { document.documentElement.lang = ui.locale; }, [ui.locale]);
  const { run, history, busy, connected, error } = state;
  const active = !!run && !isTerminal(run.status);
  const allRuns = run ? [...history, run] : history;
  const timeline = allRuns.filter(item => item.kind === kind);
  const chatSessions = ui.sessions.filter(session => session.kind !== "pipeline");
  const taskRun = latestTaskRun(timeline);
  const currentRun = run?.kind === kind ? run : undefined;
  const mode = workspaceModes[kind];
  const ViewIcon = viewIcons[view];
  const composer = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    setRail(!matchMedia("(max-width: 760px)").matches);
    const workbench = createPersonal("/api", value => { latest.current = value; setState(value); }, setUi);
    controller.current = workbench;
    return () => workbench.close();
  }, []);

  useEffect(() => {
    if (!run) return;
    setKind(run.kind);
    setView(current => current === "chat" || current === "pipeline" ? run.kind : current);
  }, [run?.id, run?.kind]);

  useEffect(() => {
    function sync() {
      const routed = workbenchView(new URL(location.href));
      setView(current => routed ?? (current === "gallery" ? kind : current));
    }
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, [kind]);

  useEffect(() => {
    document.title = view === "gallery" ? "Gallery | Agent Orbit" : "Agent Orbit";
  }, [view]);

  function open(target: WorkbenchView) {
    if (target === "chat" || target === "pipeline") {
      if (target === "chat" && ui.model.provider === "none") controller.current?.choose(defaults.model);
      setKind(target);
    }
    setView(target);
    pushWorkbenchView(target);
  }
  // A run owns its runtime, so leave Deep Agents or Workflow only after it finishes.
  const locked = (target: WorkbenchView) => (target === "chat" || target === "pipeline") &&
    (busy || active) && run?.kind !== target;

  function show(next: Panel, item: Run | undefined = run ?? allRuns.at(-1)) {
    if (next === "observe") {
      if (item) setInspectId(item.id);
      open("observe");
    } else setSettings(next === "settings");
  }
  const controls = { ui, api: controller.current, t, disabled: busy || active, show };

  async function send() {
    if (await controller.current?.start(kind, prompt)) setPrompt("");
  }

  return (
    <WorkbenchCopy.Provider value={t}>
    <main className="workbench" data-rail={rail}>
      <aside id="navigation" inert={!rail} className="workbench-rail flex flex-col gap-3 px-4 py-3 min-[761px]:gap-5 min-[761px]:px-5 min-[761px]:py-6">
        <h1 className="workbench-brand">
          <span className="workbench-logo" aria-hidden="true" /> Agent Orbit
        </h1>
        <nav className="workbench-nav" aria-label={t.views}>
          <Button variant="ghost" className="workbench-mode" aria-current={view === "chat" ? "page" : undefined}
            disabled={locked("chat")} onClick={() => open("chat")}>
            <Sparkles /> {t.chat}
          </Button>
          <div className="orbit-tree" role="group" aria-label={t.recent}>
            <Button variant="ghost" className="orbit-tree-new" disabled={busy || active}
              onClick={() => { controller.current?.reset(); setPrompt(""); open("chat"); }}>
              <Plus /> {t.newSession}
            </Button>
            <div className="orbit-history">
              {chatSessions.map(session => <Button key={session.id} variant="ghost" title={session.title}
                data-status={session.status}
                aria-current={view === "chat" && session.id === currentRun?.thread_id} disabled={busy || active}
                onClick={() => { setPrompt(""); open("chat"); void controller.current?.open(session.id); }}>
                <span>{session.title}</span><small>{session.runs.length}</small>
              </Button>)}
            </div>
          </div>
          {(["pipeline", "observe", "gallery"] as const).map(target => {
            const Icon = viewIcons[target];
            return <Button key={target} variant="ghost" className="workbench-mode"
              aria-current={view === target ? "page" : undefined} disabled={locked(target)}
              onClick={() => target === "observe" ? show("observe") : open(target)}>
              <Icon /> {t[target]}
            </Button>;
          })}
        </nav>
        <div className="orbit-bottom">
          <Button variant="ghost" className="workbench-mode" onClick={() => show("settings")}><Settings />{t.settings}</Button>
        </div>
      </aside>
      <ModelSettings {...controls} open={settings} />

      <section className="workbench-column">
        <header className="workbench-top">
          <Button variant="ghost" size="icon" aria-label={t.toggle} aria-expanded={rail}
            aria-controls="navigation" onClick={() => setRail(!rail)}><PanelLeft /></Button>
          <div className="workbench-current"><ViewIcon aria-hidden="true" /> {t[view]}</div>
          {currentRun && (view === "chat" || view === "pipeline") && <RunStatus t={t} status={currentRun.status} />}
          <Button variant="ghost" size="icon" aria-label={t.shortcuts} popoverTarget="shortcuts"><Keyboard /></Button>
          <div id="shortcuts" popover="auto" className="workbench-keys">
            <strong>{t.shortcuts}</strong>
            <p>{t.sendKey} <kbd>Enter</kbd></p>
            <p>{t.newline} <kbd>Shift + Enter</kbd></p>
          </div>
        </header>
        {view === "observe" ? <div className="workbench-page">
          <Observability {...controls} timeline={allRuns} run={allRuns.find(r => r.id === inspectId)}
            onOpened={() => setView(latest.current?.run?.kind ?? kind)} />
        </div> : view === "gallery" ? <div className="workbench-page">
          <Gallery />
        </div> : <div className="workbench-body" data-mode={kind}>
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
        </div>}
      </section>
    </main>
    </WorkbenchCopy.Provider>
  );
}
