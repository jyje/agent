"use client";

import { useEffect, useRef, useState } from "react";
import { latestTaskRun } from "@workbench/api-client";
import { chatSources, galleryState, createGalleryPlayback, galleryTurns, type GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { ScenarioDetails } from "./scenario-details";
import { ScenarioControls } from "./scenario-controls";
import { ChatWorkflow } from "@/components/agent/chat-workflow";
import { RunConversation, RunStatus } from "@/components/agent/run-presentation";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function LiveChatGallery({ active, step, select }: { active: boolean; step?: number; select: (i: number) => void }) {
  const [state, setState] = useState<GalleryPlaybackState>({ index: 0, playing: false, items: [], error: "", recording: "empty", scenarios: galleryTurns, recordings: [] });
  const playback = useRef<ReturnType<typeof createGalleryPlayback>>(null);

  const routeStep = useRef(step);
  useEffect(() => {
    const controller = createGalleryPlayback("/api", setState, select, routeStep.current);
    playback.current = controller;
    return () => controller.close();
  }, [select]);

  useEffect(() => { if (!active && state.playing) playback.current?.pause(); }, [active, state.playing]);
  useEffect(() => {
    // Initial hydration already restored the frame cursor. Only a new route seeks.
    if (routeStep.current === step) return;
    routeStep.current = step;
    if (step !== undefined && step !== state.index) playback.current?.select(step, false, false);
  }, [step, state.index]);

  const { index, playing, items, error, recording, scenarios, recordings } = state;
  const taskRun = latestTaskRun(items);
  return (
    <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <Card size="sm" className="h-fit">
        <CardContent className="space-y-3">
          <ScenarioControls index={index} scenarios={scenarios} playing={playing} recording={recording} recordings={recordings}
            newSession={() => playback.current?.newSession()} openRecording={id => playback.current?.openRecording(id)}
            select={(i, play) => playback.current?.select(i, play)}
            onAutoplayChange={auto => playback.current?.setAutoAdvance(auto)}
            toggle={auto => playing ? playback.current?.pause() : playback.current?.play(auto)} />
        </CardContent>
      </Card>
      <Card role="region" aria-label="Conversation preview" className="min-w-0 gap-0 overflow-hidden py-0">
        <CardHeader className="flex items-center justify-between border-b px-4 py-3">
          <CardTitle><h2 key={index} className="scenario-title">{scenarios[index].title}</h2></CardTitle>
          {state.current && <RunStatus status={state.current.status} />}
        </CardHeader>
        {error && <p role="alert" className="px-4 py-2 text-sm text-destructive">{error}</p>}
        <div className="h-96 min-w-0 bg-background">
          {items.length ? <RunConversation items={items} replay={state} onDecide={() => {}} showRunId={false} /> : (
            <p className="p-5 text-sm text-muted-foreground">
              {playing ? "Starting conversation…" : "Select a scenario or press Play to start."}
            </p>
          )}
        </div>
        <ChatWorkflow run={taskRun} />
        <ScenarioDetails id={scenarios[index].id ?? `chat.legacy.${index + 1}`}
          state={galleryState(items.at(-1), taskRun)} sources={chatSources} />
      </Card>
    </div>
  );
}
