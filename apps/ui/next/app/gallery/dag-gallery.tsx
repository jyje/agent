"use client";

import { useEffect, useRef, useState } from "react";
import { galleryState } from "@workbench/api-client/gallery-playback";
import { createClient } from "@workbench/api-client";
import { createWorkflowGalleryPlayback, plannedWorkflowPreview, type WorkflowGalleryState } from "@workbench/api-client/workflow-gallery-playback";
import { liveWorkflow, plannedWorkflowScenarioId, workflowScenarios, workflowSources, type WorkflowScenarioId } from "@workbench/design-tokens/workflow";
import { downloadWorkflowTrace } from "@workbench/design-tokens/workflow-replay";
import { WorkflowDag } from "@/components/agent/workflow-dag";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ScenarioDetails } from "./scenario-details";
import { ScenarioControls } from "./scenario-controls";

const scenarioIndex = (id: WorkflowScenarioId) => workflowScenarios.findIndex(item => item.id === id);
const plannedIndex = scenarioIndex(plannedWorkflowScenarioId);

export function DagGallery({ id, active, select }: { id?: WorkflowScenarioId; active: boolean; select: (index: number) => void }) {
  const [state, setState] = useState<WorkflowGalleryState>({
    index: id ? scenarioIndex(id) : 0, playing: false, frames: [], recording: "empty", error: "", recordings: [],
  });
  const playback = useRef<ReturnType<typeof createWorkflowGalleryPlayback>>(null);
  const initial = useRef(id);

  useEffect(() => {
    const api = Promise.resolve(createClient("/api"));
    const controller = createWorkflowGalleryPlayback(initial.current ? scenarioIndex(initial.current) : undefined, workflowScenarios.length, plannedIndex, () => api, setState, select);
    playback.current = controller;
    return () => controller.close();
  }, [select]);

  useEffect(() => {
    if (!active && state.playing) playback.current?.pause();
  }, [active, state.playing]);

  useEffect(() => {
    if (!id) return;
    const index = scenarioIndex(id);
    if (index !== state.index) playback.current?.select(index, false, false);
  // Route changes select a paused scenario. Playback itself also updates the route.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const selected = workflowScenarios[state.index];
  const graph = liveWorkflow(state.current ?? (state.index === plannedIndex ? plannedWorkflowPreview : { status: "running", workflow_nodes: { draft: "pending" } }));
  return (
    <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <Card size="sm" className="h-fit">
        <CardContent className="space-y-3">
          <ScenarioControls index={state.index} scenarios={workflowScenarios} playing={state.playing} recording={state.recording} recordings={state.recordings}
            newSession={() => playback.current?.newSession()} openRecording={id => playback.current?.openRecording(id)}
            select={(i, play) => playback.current?.select(i, play)}
            toggle={() => state.playing ? playback.current?.pause() : playback.current?.play()} />
        </CardContent>
      </Card>
      <Card className="min-w-0 pb-0" aria-labelledby="workflow-dag-title">
        <CardHeader>
          <CardTitle id="workflow-dag-title"><h2 key={selected.id} className="scenario-title">{selected.title}</h2></CardTitle>
          <CardDescription>{selected.summary}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {state.error && <p role="alert" className="text-sm text-destructive">{state.error}</p>}
          <WorkflowDag graph={graph} preview />
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" size="sm" disabled={!state.frames.length} onClick={() => downloadWorkflowTrace(
              selected.id, state.frames.map((run, index) => ({ at: index * 180, scenario: selected.id, graph: liveWorkflow(run) })),
            )}>Download OTLP JSON</Button>
          </div>
        </CardContent>
        <ScenarioDetails id={selected.id} state={galleryState(state.current)} sources={Object.values(workflowSources)} />
      </Card>
    </div>
  );
}
