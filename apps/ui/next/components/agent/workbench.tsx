"use client";

import { PanelLeft, Keyboard, Settings, Activity, ListChecks, WholeWord, GitBranch, Home, LayoutGrid, Plus, Search, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { type Run, isTerminal, latestTaskRun, type Kind, type WorkbenchState } from "@workbench/api-client";
import { focusRail, watchRail, chatSuggestions, pushWorkbenchView, workbenchRoute, type WorkbenchView } from "@workbench/design-tokens/workspace";
import { RunConversation, RunFeedback, RunStatus } from "@/components/agent/run-presentation";
import { chatWorkflow, liveWorkflow } from "@workbench/design-tokens/workflow";
import { authLocked, authPending, reconnectNotice, reconnecting, inference, createPersonal, defaults, type Personal } from "@workbench/api-client/personal";
import { copy, exampleHint } from "@workbench/design-tokens/locale";
import { HomeDashboard } from "@/components/agent/home-dashboard";
import { ModelSettings, type Panel } from "@/components/agent/model-settings";
import { Observability } from "@/components/agent/observability";
import { SessionRow } from "@/components/agent/session-row";
import { AuthPending } from "@/components/agent/auth-pending";
import { SignIn } from "@/components/agent/sign-in";
import { Gallery } from "@/app/gallery/gallery";
import { WorkbenchCopy } from "@/components/agent/copy";
import { TodoArtifact } from "@/components/agent/chat-workflow";
import { PromptInput } from "@/components/agent/prompt-input";
import { Button } from "@/components/ui/button";

const suggestionIcons = [Sparkles, GitBranch, ListChecks, WholeWord];

const viewIcons = { home: Home, sessions: Sparkles, observe: Activity, gallery: LayoutGrid, settings: Settings } as const;

// Every sidebar view renders in the main column, so the sidebar stays in place.
export function Workbench({ initialView = "home", initialSessionId }: { initialView?: WorkbenchView; initialSessionId?: string }) {
  const [state, setState] = useState<WorkbenchState>({ history: [], busy: false, connected: true, error: "" });
  const controller = useRef<Personal | undefined>(undefined);
  const [rail, setRail] = useState(true);
  const [kind, setKind] = useState<Kind>("chat");
  const [prompt, setPrompt] = useState("");
  const [sessionQuery, setSessionQuery] = useState("");
  const [ui, setUi] = useState(defaults);
  const filteredSessions = sessionQuery.trim()
    ? ui.sessions.filter(s => s.title.toLowerCase().includes(sessionQuery.trim().toLowerCase()))
    : ui.sessions;
  const [view, setView] = useState<WorkbenchView>(initialView);
  const [inspectId, setInspectId] = useState("");
  const t = copy(ui.locale, "next");
  useEffect(() => { document.documentElement.lang = ui.locale; }, [ui.locale]);
  const { run, history, busy, connected, error } = state;
  const active = !!run && !isTerminal(run.status);
  const timeline = run ? [...history, run] : history;
  const taskRun = latestTaskRun(timeline);
  const currentRun = run;
  const ViewIcon = viewIcons[view];
  const composer = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const unwatch = watchRail(setRail);
    const workbench = createPersonal("/api", setState, setUi);
    controller.current = workbench;
    const routed = workbenchRoute(new URL(location.href));
    if (routed.traceId) setInspectId(routed.traceId);
    const targetSession = initialSessionId ?? routed.sessionId;
    if (targetSession) void workbench.open(targetSession);
    return () => { unwatch(); workbench.close(); };
  }, [initialSessionId]);

  useEffect(() => {
    if (!run) return;
    setKind(run.kind);
    if (view === "sessions") {
      pushWorkbenchView("sessions", false, { sessionId: run.thread_id, replace: true });
    }
  }, [run?.id, run?.kind, run?.thread_id, view]);

  useEffect(() => {
    function sync() {
      const routed = workbenchRoute(new URL(location.href));
      setView(routed.view);
      if (routed.view === "observe") setInspectId(routed.traceId ?? "");
      if (routed.view === "sessions" && routed.sessionId) {
        void controller.current?.open(routed.sessionId);
      }
    }
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);

  useEffect(() => {
    document.title = view === "gallery" ? "Gallery | jyje/agent" : "jyje/agent";
  }, [view]);

  function open(target: WorkbenchView, options?: { sessionId?: string; traceId?: string; replace?: boolean }) {
    if (rail && matchMedia("(max-width: 760px)").matches) {
      setRail(false);
      focusRail(false);
    }
    setView(target);
    pushWorkbenchView(target, false, options);
  }

  function newSession() {
    controller.current?.reset();
    setPrompt("");
    if (ui.model.provider === "none") controller.current?.choose(defaults.model);
    setKind("chat");
    open("sessions");
  }

  function openSession(id: string) {
    setPrompt("");
    open("sessions", { sessionId: id });
    void controller.current?.open(id);
  }

  function show(next: Panel, item?: Run) {
    if (next === "observe") {
      setInspectId(item?.id ?? "");
      open("observe", { traceId: item?.id });
    } else if (next === "settings") {
      open("settings");
    }
  }
  const controls = { ui, api: controller.current, t, disabled: busy || active, show };

  async function send(message: string) {
    const started = await controller.current?.start(kind, message);
    if (started) setPrompt("");
    return started;
  }

  if (authPending(ui)) return <AuthPending ui={ui} t={t} />;
  if (authLocked(ui)) return <SignIn ui={ui} api={controller.current} t={t} />;

  return (
    <WorkbenchCopy.Provider value={t}>
    <main className="workbench" data-rail={rail}>
      <a href="#workspace-content" className="workspace-skip">{t.skip}</a>
      <aside onKeyDown={event => {
        if (event.key === "Escape" && !event.defaultPrevented) {
          setRail(false);
          focusRail(false);
        }
      }} id="navigation" inert={!rail} className="workbench-rail flex flex-col gap-3 px-4 py-3 min-[761px]:gap-5 min-[761px]:px-5 min-[761px]:py-6">
        <h1 className="workbench-brand">
          <button type="button" className="workbench-brand-link" aria-current={view === "home" ? "page" : undefined}
            onClick={() => open("home")}>
            <span className="workbench-logo" aria-hidden="true" /> jyje/agent
          </button>
        </h1>
        <nav className="workbench-nav" aria-label={t.views}>
          <div className="agent-sessions-row">
            <Button variant="ghost" className="workbench-mode" aria-current={view === "sessions" ? "page" : undefined}
              onClick={() => open("sessions")}>
              <Sparkles /> {t.sessions}
            </Button>
            <Button variant="ghost" size="icon" className="agent-session-add"
              aria-label={t.newSession} title={t.newSession} disabled={busy || active}
              onClick={newSession}>
              <Plus />
            </Button>
          </div>
          {ui.sessions.length > 0 && (
            <div className="agent-tree" role="group" aria-label={t.recent}>
              {ui.sessions.length >= 3 && (
                <label className="agent-session-search">
                  <Search aria-hidden="true" />
                  <input type="search" value={sessionQuery} onChange={e => setSessionQuery(e.target.value)}
                    placeholder={t.searchSessions} aria-label={t.searchSessions} />
                </label>
              )}
              <div className="agent-history">
                {filteredSessions.map(session => (
                  <SessionRow key={session.id} session={session}
                    active={view === "sessions" && session.id === currentRun?.thread_id}
                    disabled={busy || active} t={t}
                    onOpen={openSession}
                    onRename={(id, title) => { void controller.current?.renameSession(id, title); }}
                    onPin={(id, pinned) => { void controller.current?.pinSession(id, pinned); }}
                    onFork={id => { setPrompt(""); open("sessions"); void controller.current?.forkSession(id); }}
                    onInspect={s => show("observe", s.runs.length ? ({ id: s.runs[s.runs.length - 1] } as Run) : undefined)}
                    onDelete={id => { void controller.current?.deleteSession(id); }} />
                ))}
              </div>
            </div>
          )}
          {(["observe", "gallery"] as const).map(target => {
            const Icon = viewIcons[target];
            return <Button key={target} variant="ghost" className="workbench-mode"
              aria-current={view === target ? "page" : undefined}
              onClick={() => target === "observe" ? show("observe") : open(target)}>
              <Icon /> {t[target]}
            </Button>;
          })}
        </nav>
        <div className="agent-bottom">
          <Button variant="ghost" className="workbench-mode" aria-current={view === "settings" ? "page" : undefined}
            onClick={() => open("settings")}><Settings />{t.settings}</Button>
        </div>
      </aside>

      <section id="workspace-content" tabIndex={-1} className="workbench-column">
        <header className="workbench-top">
          <Button variant="ghost" size="icon" aria-label={t.toggle} aria-expanded={rail}
            aria-controls="navigation" onClick={() => { setRail(!rail); focusRail(!rail); }}><PanelLeft /></Button>
          <div className="workbench-current"><ViewIcon aria-hidden="true" /> {t[view]}</div>
          {currentRun && view === "sessions" && <RunStatus t={t} status={currentRun.status} />}
          {ui.auth?.guest && <div className="workbench-guest">
            <span>{t.guestView}<small>{t.guestNotSaved}</small></span>
            <Button variant="outline" size="sm" onClick={() => void controller.current?.signOut()}>{t.signIn}</Button>
          </div>}
          <Button variant="ghost" size="icon" aria-label={t.shortcuts} popoverTarget="shortcuts"><Keyboard /></Button>
          <div id="shortcuts" popover="auto" className="workbench-keys">
            <strong>{t.shortcuts}</strong>
            <p>{t.sendKey} <kbd>Enter</kbd></p>
            <p>{t.newline} <kbd>Shift + Enter</kbd></p>
          </div>
        </header>
        {view === "home" ? <div className="workbench-page">
          <HomeDashboard ui={ui} t={t} ready={connected} onNavigate={open} onNewSession={newSession} onOpenSession={openSession} />
        </div> : view === "settings" ? <div className="workbench-page">
          <ModelSettings {...controls} />
        </div> : view === "observe" ? <div className="workbench-page">
          <Observability ui={ui} api={controller.current} t={t} focus={inspectId} onOpen={openSession} />
        </div> : view === "gallery" ? <div className="workbench-page">
          {ui.loaded && <Gallery />}
        </div> : <div className="workbench-body" data-mode={kind}>
          <div className="workbench-flow" data-empty={!timeline.length}>
            <div className="min-h-0 flex-1">
              {timeline.length === 0 ? (
                <div className="workbench-empty">
                  <div className="workbench-welcome">
                    <span className="workbench-emblem" aria-hidden="true">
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
              <TodoArtifact key={kind} graph={kind === "chat" ? chatWorkflow(taskRun) : liveWorkflow(currentRun)}
                title={kind === "chat" ? t.todos : t.workflowSteps} run={kind === "chat" ? taskRun : currentRun} />
              <PromptInput controls={controls} kind={kind} value={prompt} onChange={setPrompt} onSubmit={send}
                busy={busy} active={active} textareaRef={composer} onCancel={() => controller.current?.cancel()} />
              {!timeline.length && <div className="workbench-suggestions">
                {chatSuggestions.map(({ label, prompt }, index) => {
                  const Icon = suggestionIcons[index];
                  return <Button key={label} variant="outline" size="sm"
                    onClick={() => { setPrompt(prompt); composer.current?.focus(); }}>
                    <Icon />{t.suggestions[index]}<small>{exampleHint(inference(ui, "chat"), t)}</small>
                  </Button>;
                })}
              </div>}
            </footer>

          </div>
        </div>}
      </section>
    </main>
    </WorkbenchCopy.Provider>
  );
}
