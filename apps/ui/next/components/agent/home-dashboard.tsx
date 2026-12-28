"use client";

import { Activity, GitBranch, GitFork, KeyRound, LayoutGrid, Pin, Plus, Settings, Sparkles } from "lucide-react";
import { workspaceSummary, type PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import type { WorkbenchView } from "@workbench/design-tokens/workspace";
import { Button } from "@/components/ui/button";

export function HomeDashboard({ ui, t, ready, onNavigate, onNewSession, onOpenSession }: {
  ui: PersonalState;
  t: Copy;
  ready: boolean;
  onNavigate: (view: WorkbenchView) => void;
  onNewSession: () => void;
  onOpenSession: (id: string) => void;
}) {
  const summary = workspaceSummary(ui);
  const liveModels = ui.models.filter(m => !["fake", "none", "server"].includes(m.provider)).length;
  const recentSessions = ui.sessions.slice(0, 5);
  const waitingSession = ui.sessions.find(s => s.status === "waiting");

  const features = [
    { key: "dag", icon: GitBranch, title: t.homeFeatureDagTitle, desc: t.homeFeatureDagDesc, action: () => onNavigate("gallery") },
    { key: "fork", icon: GitFork, title: t.homeFeatureForkTitle, desc: t.homeFeatureForkDesc, action: onNewSession },
    { key: "providers", icon: KeyRound, title: t.homeFeatureProvidersTitle, desc: t.homeFeatureProvidersDesc, action: () => onNavigate("settings") },
    { key: "observe", icon: Activity, title: t.homeFeatureObserveTitle, desc: t.homeFeatureObserveDesc, action: () => onNavigate("observe") },
  ];

  return (
    <div className="agent-home">
      <section className="agent-home-hero" aria-label={t.homeTitle}>
        <div className="agent-home-hero-head">
          <span className="workbench-logo" aria-hidden="true" />
          <h2>{t.homeTitle}</h2>
          <span className="agent-home-eyebrow">jyje/agent</span>
        </div>
        <p>{t.homeTagline}</p>
        <div className="agent-home-cta">
          <Button size="sm" onClick={onNewSession}><Plus /> {t.homeStart}</Button>
          <Button size="sm" variant="outline" onClick={() => onNavigate("gallery")}><LayoutGrid /> {t.homeExploreGallery}</Button>
          <Button size="sm" variant="outline" onClick={() => onNavigate("settings")}><Settings /> {t.homeConfigureModels}</Button>
        </div>
      </section>

      <section className="agent-home-section" aria-label={t.homeStatusTitle}>
        <h3>{t.homeStatusTitle}</h3>
        <div className="agent-home-kpis">
          <div className="agent-home-kpi" data-status={ready ? "online" : undefined}>
            <span>{t.homeRuntime}</span>
            <strong>{ready ? t.homeConnected : t.homeOffline}</strong>
            <small>
              {ui.server?.managed
                ? (ui.runtime?.remote_version || ui.server?.remote_version
                    ? `${t.runtimeRemote} (Aegra v${ui.runtime?.remote_version || ui.server?.remote_version})`
                    : t.homeManagedAegra)
                : ui.auth?.guest ? t.homeGuestRuntime : t.homeDirectSqlite}
            </small>
          </div>
          <button type="button" className="agent-home-kpi" onClick={() => onNavigate("settings")}>
            <span>{t.homeProvidersLabel}</span>
            <strong>{liveModels}</strong>
            <small>{(ui.serverProviders ?? ui.savedProviders).length} {t.providers}</small>
          </button>
          <button type="button" className="agent-home-kpi" data-alert={summary.waiting > 0 || undefined}
            onClick={() => waitingSession ? onOpenSession(waitingSession.id) : onNavigate("sessions")}>
            <span>{t.sessions}</span>
            <strong>{ui.sessions.length}</strong>
            <small>{t.homeWaitingLabel}: {summary.waiting}</small>
          </button>
          <button type="button" className="agent-home-kpi" onClick={() => onNavigate("observe")}>
            <span>{t.totalTokens}</span>
            <strong>{summary.total_tokens.toLocaleString()}</strong>
            <small>{summary.calls} {t.calls} · {t.approvalRate} {summary.approvalRate == null ? "–" : `${summary.approvalRate}%`}</small>
          </button>
        </div>
      </section>

      <section className="agent-home-section" aria-label={t.homeFeaturesTitle}>
        <h3>{t.homeFeaturesTitle}</h3>
        <div className="agent-home-features">
          {features.map(item => {
            const Icon = item.icon;
            return (
              <button key={item.key} type="button" className="agent-home-feature" onClick={item.action}>
                <Icon aria-hidden="true" />
                <strong>{item.title}</strong>
                <p>{item.desc}</p>
              </button>
            );
          })}
        </div>
      </section>

      <section className="agent-home-section" aria-label={t.homeRecentTitle}>
        <h3>{t.homeRecentTitle}</h3>
        {recentSessions.length > 0 ? (
          <div className="agent-home-recent">
            {recentSessions.map(session => (
              <button key={session.id} type="button" className="agent-home-recent-row" onClick={() => onOpenSession(session.id)}>
                {session.pinned ? <Pin aria-hidden="true" /> : session.forked_from ? <GitFork aria-hidden="true" /> : <Sparkles aria-hidden="true" />}
                <span>{session.title}</span>
                {session.status && <span className="obs-status" data-status={session.status}>{t[session.status]}</span>}
              </button>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{t.homeNoSessions}</p>
        )}
      </section>
    </div>
  );
}
