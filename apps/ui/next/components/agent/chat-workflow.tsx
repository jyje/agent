"use client";

import { useCopy } from "./copy";

import { workflowProgress, type Run } from "@workbench/api-client";
import { chatWorkflow } from "@workbench/design-tokens/workflow";

import { WorkflowDag } from "./workflow-dag";

export function ChatWorkflow({ run }: { run?: Run }) {
  const t = useCopy();
  const graph = chatWorkflow(run);
  if (!graph.nodes.length) return null;

  return (
    <section className="chat-workflow" aria-label="Chat workflow" data-plan-revision={run?.workflow_plan?.plan_revision}>
      <details className="mb-2 text-sm">
        <summary className="cursor-pointer font-medium">{t.todos} ({graph.nodes.length})</summary>
        <ol className="mt-2 list-decimal space-y-1 ps-5">
          {graph.nodes.map(node => (
            <li key={node.id}>{node.label} · {t[node.state === "pending" ? "queued" : node.state]}</li>
          ))}
        </ol>
      </details>
      {run?.workflow_execution && run.model_label && (
        <div className="model-meter" data-active={!!run.model_activity}>
          <span>{workflowProgress(run, t)}</span>
          <progress aria-label={t.progress} max={graph.nodes.length} value={graph.nodes.filter(node => node.state === "done").length} />
        </div>
      )}
      <WorkflowDag graph={graph} initialHorizontal />
    </section>
  );
}
