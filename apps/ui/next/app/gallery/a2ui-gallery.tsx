"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { A2uiSurface } from "@a2ui/react";
import { createA2uiSession, type A2uiAction, type A2uiSession } from "@workbench/api-client/a2ui";
import { a2uiMessages, a2uiSources, a2uiState, a2uiTurns, createA2uiPlayback } from "@workbench/api-client/a2ui-gallery";
import type { GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { ScenarioDetails } from "./scenario-details";
import { ScenarioControls } from "./scenario-controls";
import { RunConversation, RunStatus } from "@/components/agent/run-presentation";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function A2uiGallery({ active, step, select }: { active: boolean; step?: number; select: (i: number) => void }) {
  const [state, setState] = useState<GalleryPlaybackState>({ index: 0, playing: false, items: [], error: "", recording: "empty", scenarios: a2uiTurns, recordings: [] });
  const playback = useRef<ReturnType<typeof createA2uiPlayback>>(null);
  const [session, setSession] = useState<A2uiSession>();
  const [surfaces, setSurfaces] = useState<{ list: ReturnType<A2uiSession["surfaces"]>; errors: string[] }>({ list: [], errors: [] });
  const [actions, setActions] = useState<A2uiAction[]>([]);

  const routeStep = useRef(step);
  useEffect(() => {
    const controller = createA2uiPlayback("/api", setState, select, routeStep.current);
    playback.current = controller;
    return () => controller.close();
  }, [select]);

  useEffect(() => {
    const created = createA2uiSession(action => setActions(previous => [...previous, action]));
    setSession(created);
    return () => created.dispose();
  }, []);

  useEffect(() => { if (!active && state.playing) playback.current?.pause(); }, [active, state.playing]);
  useEffect(() => {
    // Initial hydration already restored the frame cursor. Only a new route seeks.
    if (routeStep.current === step) return;
    routeStep.current = step;
    if (step !== undefined && step !== state.index) playback.current?.select(step, false, false);
  }, [step, state.index]);

  const { index, playing, items, error, recording, scenarios, recordings } = state;
  const messages = useMemo(() => a2uiMessages(items), [items]);
  useEffect(() => {
    if (!session) return;
    const before = session.generation;
    session.apply(messages);
    // The surfaces were rebuilt, so what the user typed into them is gone with them.
    if (session.generation !== before) setActions([]);
    setSurfaces({ list: session.surfaces(), errors: session.errors });
  }, [session, messages]);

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
      <Card role="region" aria-label="A2UI preview" className="min-w-0 gap-0 overflow-hidden py-0">
        <CardHeader className="flex items-center justify-between border-b px-4 py-3">
          <CardTitle><h2 key={index} className="scenario-title">{scenarios[index].title}</h2></CardTitle>
          {state.current && <RunStatus status={state.current.status} />}
        </CardHeader>
        {error && <p role="alert" className="px-4 py-2 text-sm text-destructive">{error}</p>}
        {surfaces.errors.length > 0 && <div role="alert" className="px-4 py-2 text-sm text-destructive">
          {surfaces.errors.map((message, i) => <p key={i}>A2UI message rejected: {message}</p>)}
        </div>}
        <div className="min-w-0 divide-y">
          <section aria-label="Surface" className="a2ui-theme min-h-40 min-w-0 p-4">
            <h3 className="mb-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">Surface</h3>
            {surfaces.list.length ? surfaces.list.map(({ key, surface }) => (
              <A2uiSurface key={key} surface={surface} />
            )) : (
              <p className="text-sm text-muted-foreground">
                {playing ? "Waiting for the agent…" : items.length ? "The agent has not shown a surface." : "Select a scenario or press Play to start."}
              </p>
            )}
          </section>
          <section aria-label="Conversation" className="h-80 min-w-0 bg-background">
            {items.length ? <RunConversation items={items} replay={state} onDecide={() => {}} showRunId={false} /> : (
              <p className="p-4 text-sm text-muted-foreground">{playing ? "Starting conversation…" : "The conversation appears here."}</p>
            )}
          </section>
        </div>
        {actions.length > 0 && <section aria-label="Renderer to agent" className="border-t px-4 py-3">
          <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Renderer to agent</h3>
          <pre className="overflow-x-auto text-xs" aria-label="Actions sent">{JSON.stringify({ version: "1.0", action: actions.at(-1) }, null, 2)}</pre>
        </section>}
        <ScenarioDetails id={scenarios[index].id ?? `a2ui.${index + 1}`} state={a2uiState(items, actions)} sources={a2uiSources} />
      </Card>
    </div>
  );
}
