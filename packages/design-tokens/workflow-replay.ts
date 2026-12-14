import type { WorkflowGraph, WorkflowScenarioId } from "./workflow";

type Frame = { at: number; scenario: WorkflowScenarioId; graph: WorkflowGraph };

export function downloadWorkflowTrace(id: WorkflowScenarioId, frames: Frame[]) {
  const randomHex = (bytes: number) => Array.from(crypto.getRandomValues(new Uint8Array(bytes)),
    value => value.toString(16).padStart(2, "0")).join("");
  const start = Date.now();
  const timestamp = (at: number) => String(start + at) + "000000";
  const attribute = (key: string, stringValue: string) => ({ key, value: { stringValue } });
  const trace = {
    resourceSpans: [{
      resource: { attributes: [attribute("service.name", "workbench-gallery")] },
      scopeSpans: [{
        scope: { name: "workbench.gallery.replay" },
        spans: [{
          traceId: randomHex(16), spanId: randomHex(8), name: id, kind: 1,
          startTimeUnixNano: timestamp(0),
          endTimeUnixNano: timestamp(frames[frames.length - 1].at + 1),
          events: frames.map(({ at, scenario, graph }) => ({
            name: "workflow.frame", timeUnixNano: timestamp(at),
            attributes: [
              attribute("workbench.scenario", scenario),
              attribute("workbench.graph", JSON.stringify(graph)),
            ],
          })),
        }],
      }],
    }],
  };
  const url = URL.createObjectURL(new Blob([JSON.stringify(trace, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${id}.otlp.json`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
