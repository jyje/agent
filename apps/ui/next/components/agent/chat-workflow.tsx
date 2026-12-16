"use client";

import { useState } from "react";
import {
  ChevronDown, Circle, CircleCheck, CircleDot, CircleHelp, CircleSlash, CircleX, GitBranch, ListChecks, ListTodo,
} from "lucide-react";
import { workflowProgress, type Run } from "@workbench/api-client";
import { chatWorkflow, todoSections, type WorkflowGraph, type WorkflowNode } from "@workbench/design-tokens/workflow";
import { Button } from "@/components/ui/button";
import {
  Trace, TraceCollapsible, TraceCollapsibleContent, TraceCollapsibleTrigger, TraceDescription, TraceIcon, TraceLine, TraceTitle,
} from "@/components/ui/trace";
import { useCopy } from "./copy";
import { WorkflowDag } from "./workflow-dag";

const icons = {
  pending: Circle, running: CircleDot, waiting: CircleHelp, done: CircleCheck,
  skipped: CircleSlash, cancelled: CircleSlash, rejected: CircleX, failed: CircleX,
} as const;

function lineStatus(state: WorkflowNode["state"]) {
  if (state === "running" || state === "waiting") return "running";
  if (state === "failed" || state === "rejected") return "error";
  return undefined;
}

function TodoItem({ node }: { node: WorkflowNode }) {
  const t = useCopy();
  const Icon = icons[node.state];
  const line = (
    <TraceLine status={lineStatus(node.state)} data-state={node.state}>
      <TraceIcon><Icon /></TraceIcon>
      <TraceTitle>{node.label}</TraceTitle>
      <TraceDescription>{t[node.state === "pending" ? "queued" : node.state]}</TraceDescription>
    </TraceLine>
  );
  // A finished task keeps its output, so the list doubles as evidence of what ran.
  if (!node.artifacts?.length) return line;
  return (
    <TraceCollapsible>
      <TraceCollapsibleTrigger>{line}</TraceCollapsibleTrigger>
      <TraceCollapsibleContent>
        {node.artifacts.map(file => (
          <figure key={file.name} className="todo-output">
            <figcaption>{file.name}</figcaption>
            <pre>{file.content}</pre>
          </figure>
        ))}
      </TraceCollapsibleContent>
    </TraceCollapsible>
  );
}

function Section({ label, icon: Icon, nodes, defaultOpen }: {
  label: string; icon: typeof ListTodo; nodes: WorkflowNode[]; defaultOpen: boolean;
}) {
  return (
    <TraceCollapsible defaultOpen={defaultOpen}>
      <TraceCollapsibleTrigger>
        <TraceLine>
          <TraceIcon><Icon /></TraceIcon>
          <TraceTitle>{label}</TraceTitle>
          <TraceDescription>{nodes.length}</TraceDescription>
        </TraceLine>
      </TraceCollapsibleTrigger>
      <TraceCollapsibleContent>
        <Trace>{nodes.map(node => <TodoItem key={node.id} node={node} />)}</Trace>
      </TraceCollapsibleContent>
    </TraceCollapsible>
  );
}

// The to-do list is an artifact pinned above the prompt: a Queue list with a DAG view of the same tasks.
export function TodoArtifact({ graph, title, run }: { graph: WorkflowGraph; title: string; run?: Run }) {
  const t = useCopy();
  const [open, setOpen] = useState(true);
  const [view, setView] = useState<"list" | "graph">("list");
  if (!graph.nodes.length) return null;
  const { left, finished, done } = todoSections(graph);
  const progress = run?.workflow_execution && run.model_label ? workflowProgress(run, t) : "";

  return (
    <section className="todo-artifact" aria-label={title} data-open={open} data-view={view}
      data-plan-revision={run?.workflow_plan?.plan_revision}>
      <header>
        <ListTodo aria-hidden="true" />
        <h2>{title}</h2>
        <span className="todo-count">{done}/{graph.nodes.length}</span>
        <div role="group" aria-label={title} className="todo-actions">
          <Button variant="ghost" size="icon-sm" aria-label={t.listView} title={t.listView}
            aria-pressed={view === "list"} onClick={() => { setView("list"); setOpen(true); }}><ListChecks /></Button>
          <Button variant="ghost" size="icon-sm" aria-label={t.graphView} title={t.graphView}
            aria-pressed={view === "graph"} onClick={() => { setView("graph"); setOpen(true); }}><GitBranch /></Button>
          <Button variant="ghost" size="icon-sm" aria-label={open ? t.collapse : t.expand} title={open ? t.collapse : t.expand}
            aria-expanded={open} onClick={() => setOpen(!open)}><ChevronDown className="todo-chevron" /></Button>
        </div>
      </header>
      <progress aria-label={t.progress} max={graph.nodes.length} value={done} />
      {open && (view === "graph" ? <WorkflowDag graph={graph} initialHorizontal /> : (
        <Trace className="todo-list">
          {left.length > 0 && <Section label={t.toDo} icon={ListTodo} nodes={left} defaultOpen />}
          {finished.length > 0 && <Section key={left.length ? "partial" : "all"} label={t.completed}
            icon={ListChecks} nodes={finished} defaultOpen={!left.length} />}
        </Trace>
      ))}
      {progress && <p className="todo-model" role="status" data-active={!!run?.model_activity}>{progress}</p>}
    </section>
  );
}

export function ChatWorkflow({ run }: { run?: Run }) {
  const t = useCopy();
  return <TodoArtifact graph={chatWorkflow(run)} title={t.todos} run={run} />;
}
