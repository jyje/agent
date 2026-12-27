"use client";

import type { ReactNode } from "react";
import type { Run } from "@workbench/api-client";
import { runMetaDetails, runModelMeta, type SavedProvider } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card";

export function RunMeta({ run, savedProviders, icon, t, onInspect }: {
  run: Run;
  savedProviders?: readonly SavedProvider[];
  icon?: ReactNode;
  t: Copy;
  onInspect: () => void;
}) {
  const meta = runModelMeta(run, savedProviders);
  const details = runMetaDetails(run, savedProviders);
  if (!meta) return null;
  return (
    <HoverCard openDelay={150} closeDelay={100}>
      <HoverCardTrigger asChild>
        <button type="button" className="agent-meta-trigger" onClick={onInspect}>
          {icon}
          <span>{meta}</span>
        </button>
      </HoverCardTrigger>
      <HoverCardContent align="start" side="top" collisionPadding={12} className="agent-meta-card">
        <dl>
          {details.provider && <><dt>{t.providers}</dt><dd>{details.provider}</dd></>}
          {details.model && <><dt>{t.model}</dt><dd>{details.model}{details.effort ? ` (${details.effort})` : ""}</dd></>}
          {details.latency && <><dt>{t.latency}</dt><dd>{details.latency}</dd></>}
          {details.ttft && <><dt>{t.ttft}</dt><dd>{details.ttft}</dd></>}
          {details.tps && <><dt>{t.speed}</dt><dd>{details.tps}</dd></>}
          {details.tokens && <><dt>{t.totalTokens}</dt><dd>{details.tokens}</dd></>}
          {details.calls && <><dt>{t.calls}</dt><dd>{details.calls}</dd></>}
          {details.checkpoint && <><dt>{t.checkpoint}</dt><dd>{details.checkpoint}</dd></>}
        </dl>
      </HoverCardContent>
    </HoverCard>
  );
}
