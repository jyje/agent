"use client";

import type { PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";

const bars = (count: number) => Array.from({ length: count }, (_, index) => <i key={index} />);

// Stands in for the whole app, also in the server-rendered page, until the sign-in state is known.
export function AuthPending({ ui, t }: { ui: PersonalState; t: Copy }) {
  if (ui.loaded) return <main className="agent-sign-in agent-auth-failed">
    <span className="workbench-logo" aria-hidden="true" />
    <p role="alert">{t.unreachable}</p>
    <Button type="button" variant="outline" onClick={() => location.reload()}>{t.retryConnection}</Button>
  </main>;
  return <main className="agent-skeleton" aria-busy="true">
    <p role="status" className="sr-only">{t.loading}</p>
    <div className="agent-skeleton-rail" aria-hidden="true">{bars(6)}</div>
    <div aria-hidden="true">
      <div className="agent-skeleton-top">{bars(1)}</div>
      <div className="agent-skeleton-body">{bars(7)}</div>
    </div>
  </main>;
}
