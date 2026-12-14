"use client";

import { useEffect, useRef, useState } from "react";
import { latestTaskRun } from "@workbench/api-client";
import { createGalleryPlayback, galleryTurns, type GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { ScenarioControls } from "./scenario-controls";
import { ChatWorkflow } from "@/components/agent/chat-workflow";
import { RunConversation, RunStatus } from "@/components/agent/run-presentation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function LiveChatGallery({ active }: { active: boolean }) {
  const [state, setState] = useState<GalleryPlaybackState>({ index: 0, playing: false, items: [], error: "", recording: "empty", scenarios: galleryTurns, recordings: [] });
  const playback = useRef<ReturnType<typeof createGalleryPlayback>>(null);

  useEffect(() => {
    const controller = createGalleryPlayback("/api", setState);
    playback.current = controller;
    return () => controller.close();
  }, []);

  useEffect(() => { if (!active) playback.current?.pause(); }, [active]);

  const { index, playing, items, error, recording, scenarios, recordings } = state;
  const taskRun = latestTaskRun(items);
  const todos = taskRun?.workflow_tasks ?? taskRun?.todos;
  return (
    <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <Card size="sm" className="h-fit">
        <CardContent className="space-y-3">
          <ScenarioControls index={index} count={scenarios.length} playing={playing} recording={recording} recordings={recordings}
            newSession={() => playback.current?.newSession()} openRecording={id => playback.current?.openRecording(id)}
            select={position => playback.current?.select(position)}
            toggle={() => playing ? playback.current?.pause() : playback.current?.play()} />
          <div className="grid gap-1">
            {scenarios.map((turn, position) => (
              <Button key={turn.title} variant={position === index ? "secondary" : "ghost"} aria-pressed={position === index}
                className="h-auto justify-start whitespace-normal text-start"
                onClick={() => playback.current?.select(position, { autoplay: true })}>
                {turn.title}
              </Button>
            ))}
          </div>
        </CardContent>
      </Card>
      <Card role="region" aria-label="Conversation preview" className="min-w-0 gap-0 overflow-hidden py-0">
        <CardHeader className="flex items-center justify-between border-b px-4 py-3">
          <CardTitle><h2>{scenarios[index].title}</h2></CardTitle>
          {items.length > 0 && <RunStatus status={items[items.length - 1].status} />}
        </CardHeader>
        <ChatWorkflow run={taskRun} />
        {error && <p role="alert" className="px-4 py-2 text-sm text-destructive">{error}</p>}
        <div className="h-96 min-w-0 bg-background">
          {items.length ? <RunConversation items={items} onDecide={() => {}} showRunId={false} /> : (
            <p className="p-5 text-sm text-muted-foreground">
              {playing ? "Starting conversation…" : "Select a scenario or press Play to start."}
            </p>
          )}
        </div>
        <details className="border-t px-4 py-3 text-sm">
          <summary className="cursor-pointer font-medium">Agent state</summary>
          <pre aria-label="Agent state data" className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md bg-muted p-3 text-xs">
            {JSON.stringify(items.at(-1) ? {
              thread_id: items.at(-1)?.thread_id, run_id: items.at(-1)?.id, status: items.at(-1)?.status,
              revision: items.at(-1)?.revision, tools: items.at(-1)?.tools, todos: todos ?? [], workflow_plan: taskRun?.workflow_plan,
            } : { status: "idle", todos: [] }, null, 2)}
          </pre>
        </details>
      </Card>
    </div>
  );
}
