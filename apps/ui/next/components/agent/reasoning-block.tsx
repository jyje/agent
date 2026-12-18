"use client";

import { useEffect, useRef, useState } from "react";
import { Brain, ChevronDown } from "lucide-react";
import Markdown from "react-markdown";
import type { Copy } from "@workbench/design-tokens/locale";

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
  const [open, setOpen] = useState(streaming);
  const userToggled = useRef(false);
  const prevStreaming = useRef(streaming);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    if (streaming) {
      if (!userToggled.current) setOpen(true);
    } else if (prevStreaming.current && !userToggled.current) {
      timer = setTimeout(() => setOpen(false), 450);
    }
    prevStreaming.current = streaming;
    return () => clearTimeout(timer);
  }, [streaming]);

  if (!reasoning && !streaming) return null;

  const summary = streaming
    ? t.thinking
    : durationMs != null && durationMs >= 100
      ? `${t.thoughtFor} ${durationMs < 1000 ? `${Math.round(durationMs)}ms` : `${(durationMs / 1000).toFixed(1)}s`}`
      : t.thoughtFewSeconds;

  return (
    <section className="orbit-reasoning" data-open={open} aria-label={t.reasoningLabel}>
      <button
        type="button"
        className="orbit-reasoning-trigger"
        aria-expanded={open}
        onClick={() => {
          userToggled.current = true;
          setOpen(prev => !prev);
        }}
      >
        <Brain aria-hidden="true" />
        <span className={streaming ? "orbit-reasoning-shimmer" : undefined}>{summary}</span>
        <ChevronDown className="orbit-reasoning-chevron" aria-hidden="true" />
      </button>
      {open && reasoning && (
        <div className="orbit-reasoning-content">
          <Markdown skipHtml>{reasoning}</Markdown>
        </div>
      )}
    </section>
  );
}
