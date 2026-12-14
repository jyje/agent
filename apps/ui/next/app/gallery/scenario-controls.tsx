"use client";

import { ArrowLeft, ArrowRight, Pause, Play, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";

export function ScenarioControls({ index, count, playing, recording, recordings, select, toggle, newSession, openRecording }: {
  index: number;
  count: number;
  playing: boolean;
  recording: "empty" | "saved" | "unavailable";
  select: (index: number) => void;
  toggle: () => void;
  recordings: readonly { id: string; label: string }[];
  newSession: () => void;
  openRecording: (id: string) => void;
}) {
  return (
    <div className="space-y-2">
      <h2 className="text-sm font-semibold">Scenarios <span className="tabular-nums" aria-live="polite">({index + 1}/{count})</span></h2>
      <nav aria-label="Scenario navigation" className="flex items-center gap-2">
        <Button variant="outline" size="icon-sm" aria-label="Previous scenario" disabled={index === 0}
          onClick={() => select(index - 1)}><ArrowLeft /></Button>
        <Button size="sm" onClick={toggle}>{playing ? <><Pause /> Pause</> : <><Play /> Play</>}</Button>
        <Button variant="outline" size="icon-sm" aria-label="Next scenario" disabled={index === count - 1}
          onClick={() => select(index + 1)}><ArrowRight /></Button>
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
      {recording !== "empty" && <p className="text-xs text-muted-foreground" role="status">
        {recording === "saved" ? "Recording saved on this device." : "This browser could not save the recording."}
      </p>}
    </div>
  );
}
