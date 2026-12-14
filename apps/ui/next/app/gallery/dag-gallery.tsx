"use client";

import { useEffect, useRef, useState } from "react";
import { createClient } from "@workbench/api-client";
import { createWorkflowGalleryPlayback, plannedWorkflowPreview, type WorkflowGalleryState } from "@workbench/api-client/workflow-gallery-playback";
import { liveWorkflow, plannedWorkflowScenarioId, workflowScenarios, workflowSources, type WorkflowScenarioId } from "@workbench/design-tokens/workflow";
import { downloadWorkflowTrace } from "@workbench/design-tokens/workflow-replay";
import { WorkflowDag } from "@/components/agent/workflow-dag";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ScenarioControls } from "./scenario-controls";

const scenarioIndex = (id: WorkflowScenarioId) => workflowScenarios.findIndex(item => item.id === id);
const plannedIndex = scenarioIndex(plannedWorkflowScenarioId);

export function DagGallery({ id, active, select }: { id: WorkflowScenarioId; active: boolean; select: (id: WorkflowScenarioId) => void }) {
  const [state, setState] = useState<WorkflowGalleryState>({
    index: scenarioIndex(id), playing: false, frames: [], recording: "empty", error: "", recordings: [],
  });
  const playback = useRef<ReturnType<typeof createWorkflowGalleryPlayback>>(null);
  const initial = useRef(id);

  useEffect(() => {
    const api = Promise.resolve(createClient("/api"));
    const controller = createWorkflowGalleryPlayback(scenarioIndex(initial.current), workflowScenarios.length, plannedIndex, () => api, setState,
      index => select(workflowScenarios[index].id));
    playback.current = controller;
    return () => controller.close();
  }, [select]);

  useEffect(() => {
    if (!active) playback.current?.pause();
  }, [active]);

  useEffect(() => {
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
          <ScenarioControls index={state.index} count={workflowScenarios.length} playing={state.playing} recording={state.recording} recordings={state.recordings}
            newSession={() => playback.current?.newSession()} openRecording={id => playback.current?.openRecording(id)}
            select={index => playback.current?.select(index)}
            toggle={() => state.playing ? playback.current?.pause() : playback.current?.play()} />
          <div className="grid gap-1">
            {workflowScenarios.map((scenario, index) => (
              <Button key={scenario.id} data-scenario-id={scenario.id}
                variant={state.index === index ? "secondary" : "ghost"} aria-pressed={state.index === index}
                className="h-auto justify-start whitespace-normal text-start" onClick={() => playback.current?.select(index, true)}>
                {scenario.title}
              </Button>
            ))}
          </div>
        </CardContent>
      </Card>
      <Card className="min-w-0" aria-labelledby="workflow-dag-title">
        <CardHeader>
          <CardTitle id="workflow-dag-title"><h2>{selected.title}</h2></CardTitle>
          <CardDescription>{selected.summary}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {state.error && <p role="alert" className="text-sm text-destructive">{state.error}</p>}
          <WorkflowDag graph={graph} preview />
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" size="sm" disabled={!state.frames.length} onClick={() => downloadWorkflowTrace(
              selected.id, state.frames.map((run, index) => ({ at: index * 180, scenario: selected.id, graph: liveWorkflow(run) })),
            )}>Download OTLP JSON</Button>
            <code className="text-xs text-muted-foreground">{selected.id}</code>
          </div>
          <details>
            <summary className="cursor-pointer text-sm font-medium">Source paths</summary>
            <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
              {Object.values(workflowSources).map(path => <li key={path}><code className="break-all">{path}</code></li>)}
            </ul>
          </details>
        </CardContent>
      </Card>
    </div>
  );
}
