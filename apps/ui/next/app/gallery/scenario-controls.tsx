"use client";

import { useState } from "react";
import { ArrowLeft, ArrowRight, Pause, Play, Plus } from "lucide-react";
import { useCopy } from "@/components/agent/copy";
import { Button } from "@/components/ui/button";

export function ScenarioControls({ index, scenarios, playing, recordings, select, toggle, onAutoplayChange, newSession, openRecording }: {
  index: number;
  scenarios: readonly { title: string; id?: string }[];
  playing: boolean;
  recording: "empty" | "saved" | "unavailable";
  select: (index: number, autoplay?: boolean) => void;
  toggle: (autoplay: boolean) => void;
  onAutoplayChange?: (autoplay: boolean) => void;
  recordings: readonly { id: string; label: string }[];
  newSession: () => void;
  openRecording: (id: string) => void;
}) {
  const [autoplay, setAutoplay] = useState(true);
  const t = useCopy();
  const count = scenarios.length;
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">Scenarios <span className="tabular-nums" aria-live="polite">({index + 1}/{count})</span></h2>
        <label className="scenario-autoplay">
          <input type="checkbox" checked={autoplay} onChange={e => { setAutoplay(e.target.checked); onAutoplayChange?.(e.target.checked); }} />
          <span>{t.autoplay}</span>
        </label>
      </div>
      <nav aria-label="Scenario navigation" className="flex items-center gap-2">
        <Button variant="outline" size="icon-sm" aria-label="Previous scenario" disabled={index === 0}
          onClick={() => select(index - 1, autoplay)}><ArrowLeft /></Button>
        <Button size="sm" onClick={() => toggle(autoplay)}>{playing ? <><Pause /> Pause</> : <><Play /> Play</>}</Button>
        <Button variant="outline" size="icon-sm" aria-label="Next scenario" disabled={index === count - 1}
          onClick={() => select(index + 1, autoplay)}><ArrowRight /></Button>
      </nav>
      <Button type="button" variant="outline" size="sm" onClick={newSession}><Plus /> New session</Button>
      {recordings.length > 0 && <details className="text-sm">
        <summary className="cursor-pointer">Saved recordings ({recordings.length})</summary>
        <div className="mt-1 grid gap-1">
          {recordings.map(item => (
            <Button key={item.id} variant="ghost" size="sm" className="h-auto justify-start whitespace-normal text-start"
              onClick={() => openRecording(item.id)}>{item.label}</Button>
          ))}
        </div>
      </details>}
      <div className="scenario-list">
        {scenarios.map((item, i) => (
          <Button type="button" key={item.id ?? item.title} data-scenario-id={item.id ?? `chat.legacy.${i + 1}`}
            variant={i === index ? "secondary" : "ghost"} aria-pressed={i === index}
            className="h-auto justify-start whitespace-normal text-start" onClick={() => select(i, autoplay)}>
            {item.title}
          </Button>
        ))}
      </div>
    </div>
  );
}
