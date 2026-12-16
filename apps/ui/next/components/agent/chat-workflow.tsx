"use client";

import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import {
  ChevronDown, Circle, CircleCheck, CircleDot, CircleHelp, CircleSlash, CircleX, GitBranch, ListChecks, ListTodo,
} from "lucide-react";
import { workflowProgress, type Run } from "@workbench/api-client";
import {
  chatWorkflow, todoDagPaths, todoDagRail, todoSections, type WorkflowGraph, type WorkflowNode,
} from "@workbench/design-tokens/workflow";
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

function TodoItem({ node, index, dependencies }: { node: WorkflowNode; index: number; dependencies: readonly string[] }) {
  const t = useCopy();
  const Icon = icons[node.state];
  const stateLabel = node.blocked ? t.blocked : t[node.state === "pending" ? "queued" : node.state];
  const line = (
    <TraceLine data-dag-row={index} status={lineStatus(node.state)} data-state={node.state} data-blocked={node.blocked || undefined}>
      <TraceIcon><Icon /></TraceIcon>
      <TraceTitle>{node.label}</TraceTitle>
      <TraceDescription>{stateLabel}</TraceDescription>
    </TraceLine>
  );
  const deps = dependencies.length ? (
    <p className="todo-deps">{t.dependsOn}: {dependencies.join(", ")}</p>
  ) : null;
  // A finished task keeps its output, so the list doubles as evidence of what ran.
  if (!node.artifacts?.length) return <>{line}{deps}</>;
  return (
    <TraceCollapsible>
      <TraceCollapsibleTrigger>{line}</TraceCollapsibleTrigger>
      <TraceCollapsibleContent>
        {deps}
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

function TodoDagList({ nodes, graph }: { nodes: WorkflowNode[]; graph: WorkflowGraph }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const rail = useMemo(() => todoDagRail(nodes, graph), [nodes, graph]);
  const [centers, setCenters] = useState<number[]>([]);
  const [height, setHeight] = useState(1);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !rail.laneCount) {
      setCenters([]);
      return;
    }
    let frame = 0;
    const measure = () => {
      const baseTop = el.getBoundingClientRect().top;
      const next: number[] = [];
      for (const row of el.querySelectorAll<HTMLElement>("[data-dag-row]")) {
        const index = Number(row.dataset.dagRow);
        const icon = row.querySelector<HTMLElement>("[data-slot='trace-icon']") ?? row;
        const rect = icon.getBoundingClientRect();
        if (rect.height > 0) next[index] = rect.top + rect.height / 2 - baseTop;
      }
      setCenters(next);
      setHeight(Math.max(1, el.scrollHeight));
    };
    const schedule = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(measure);
    };
    schedule();
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(schedule) : undefined;
    observer?.observe(el);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
    };
  }, [nodes, rail]);

  const paths = useMemo(() => todoDagPaths(rail, centers), [rail, centers]);
  const style = rail.railWidth ? ({ "--dag-rail-width": `${rail.railWidth}px` } as CSSProperties) : undefined;

  return (
    <div ref={containerRef} className="todo-dag-list" data-has-dag={rail.laneCount > 0 || undefined} style={style}>
      {rail.laneCount > 0 && paths.length > 0 && (
        <svg className="todo-dag-rail" aria-hidden="true" width={rail.railWidth} height={height}
          viewBox={`0 0 ${rail.railWidth} ${height}`}>
          {paths.map(edge => (
            <g key={edge.id}>
              <path className="todo-dag-edge" d={edge.line} data-kind={edge.kind} data-skipped={edge.skipped || undefined} />
              <path className="todo-dag-arrow" d={edge.arrow} data-kind={edge.kind} data-skipped={edge.skipped || undefined} />
            </g>
          ))}
        </svg>
      )}
      <Trace>
        {nodes.map((node, index) => (
          <TodoItem key={node.id} node={node} index={index}
            dependencies={rail.laneCount ? (rail.externalDependencies.get(node.id) ?? []) : (node.dependencies ?? [])} />
        ))}
      </Trace>
    </div>
  );
}

// The to-do list is an artifact pinned above the prompt: a DAG view by default with a Queue list toggle.
export function TodoArtifact({ graph, title, run }: { graph: WorkflowGraph; title: string; run?: Run }) {
  const t = useCopy();
  const [open, setOpen] = useState(true);
  const [view, setView] = useState<"list" | "graph">("graph");
  if (!graph.nodes.length) return null;
  const { done } = todoSections(graph);
  const progress = run?.workflow_execution && run.model_label ? workflowProgress(run, t) : "";

  return (
    <section className="todo-artifact" aria-label={title} data-open={open} data-view={view}
      data-plan-revision={run?.workflow_plan?.plan_revision}>
      <header>
        <ListTodo aria-hidden="true" />
        <h2>{title}</h2>
        <span className="todo-count">{done}/{graph.nodes.length}</span>
        <div role="group" aria-label={title} className="todo-actions">
          <Button variant="ghost" size="icon-sm" aria-label={t.graphView} data-tooltip={t.graphView}
            aria-pressed={view === "graph"} onClick={() => { setView("graph"); setOpen(true); }}><GitBranch /></Button>
          <Button variant="ghost" size="icon-sm" aria-label={t.listView} data-tooltip={t.listView}
            aria-pressed={view === "list"} onClick={() => { setView("list"); setOpen(true); }}><ListChecks /></Button>
          <Button variant="ghost" size="icon-sm" aria-label={open ? t.collapse : t.expand} data-tooltip={open ? t.collapse : t.expand}
            aria-expanded={open} onClick={() => setOpen(!open)}><ChevronDown className="todo-chevron" /></Button>
        </div>
      </header>
      <progress aria-label={t.progress} max={graph.nodes.length} value={done} />
      {open && (view === "graph" ? <WorkflowDag graph={graph} initialHorizontal /> : (
        <div className="todo-list">
          <TodoDagList nodes={graph.nodes} graph={graph} />
        </div>
      ))}
      {progress && <p className="todo-model" role="status" data-active={!!run?.model_activity}>{progress}</p>}
    </section>
  );
}

export function ChatWorkflow({ run }: { run?: Run }) {
  const t = useCopy();
  return <TodoArtifact graph={chatWorkflow(run)} title={t.todos} run={run} />;
}
