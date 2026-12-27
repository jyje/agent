"use client";

import { useEffect, useRef, useState } from "react";
import { Brain, ChevronDown } from "lucide-react";
import type { Copy } from "@workbench/design-tokens/locale";
import { MessageResponse } from "./message-response";

const AUTO_CLOSE_DELAY_MS = 850;

export function ReasoningBlock({
  reasoning,
  streaming = false,
  durationMs,
  t,
}: {
  reasoning?: string;
  streaming?: boolean;
  durationMs?: number | null;
  t: Copy;
}) {
  // Start closed when mounting into a live stream so CSS transitions smoothly 0fr -> 1fr.
  const [open, setOpen] = useState(false);
  const userToggled = useRef(false);
  const prevStreaming = useRef(false);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let frame: number | undefined;
    if (streaming) {
      if (!userToggled.current) {
        frame = requestAnimationFrame(() => setOpen(true));
      }
    } else if (prevStreaming.current && !userToggled.current) {
      timer = setTimeout(() => setOpen(false), AUTO_CLOSE_DELAY_MS);
    }
    prevStreaming.current = streaming;
    return () => {
      clearTimeout(timer);
      if (frame !== undefined) cancelAnimationFrame(frame);
    };
  }, [streaming]);

  if (!reasoning && !streaming) return null;

  const summary = streaming
    ? t.thinking
    : durationMs != null && durationMs >= 100
      ? `${t.thoughtFor} ${durationMs < 1000 ? `${Math.round(durationMs)}ms` : `${(durationMs / 1000).toFixed(1)}s`}`
      : t.thoughtFewSeconds;

  const visible = open && !!reasoning;

  return (
    <section className="agent-reasoning" data-open={open} aria-label={t.reasoningLabel}>
      <button
        type="button"
        className="agent-reasoning-trigger"
        aria-expanded={open}
        onClick={() => {
          userToggled.current = true;
          setOpen(prev => !prev);
        }}
      >
        <Brain aria-hidden="true" />
        <span className={streaming ? "agent-reasoning-shimmer" : undefined}>{summary}</span>
        <ChevronDown className="agent-reasoning-chevron" aria-hidden="true" />
      </button>
      <div className="agent-collapsible" data-open={visible} aria-hidden={!visible}>
        <div className="agent-collapsible-inner">
          {reasoning && (
            <div className="agent-reasoning-content">
              <MessageResponse text={reasoning} streaming={streaming} />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
