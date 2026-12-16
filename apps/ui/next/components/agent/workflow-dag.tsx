"use client";

import { useCopy } from "./copy";

import {
  ControlButton, Controls, Handle, MarkerType, Position, ReactFlow, useNodesState,
  type Edge, type Node, type NodeProps, type ReactFlowInstance,
} from "@xyflow/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, AlertCircle, ArrowDown, ArrowRight, Check, Circle, FileJson, Minus, ShieldCheck, X } from "lucide-react";

import { workflowFit as fitOptions, workflowLayoutKey, horizontalWorkflowPosition, workflowEdgeHandles, type WorkflowGraph, type WorkflowNode } from "@workbench/design-tokens/workflow";
import { WorkflowNodeDetails } from "./workflow-node-details";

const icons = {
  pending: Circle, running: Activity, waiting: ShieldCheck, done: Check,
  rejected: X, cancelled: Minus, failed: AlertCircle, skipped: Minus,
};

type FlowNode = Node<WorkflowNode & { inspect: (id: string, trigger: HTMLButtonElement) => void }, "workflow">;

function WorkflowNodeView({ data }: NodeProps<FlowNode>) {
  const t = useCopy();
  const Icon = data.kind === "artifact" ? FileJson : icons[data.state];
  return (
    <div>
      <Handle id="top" type="target" position={Position.Top} />
      <Handle id="left" type="target" position={Position.Left} />
      <button type="button" className="pipeline-node nodrag nopan" data-stage={data.id} data-state={data.state}
        data-kind={data.kind} aria-haspopup="dialog" onClick={event => data.inspect(data.id, event.currentTarget)}>
        <span className="pipeline-marker" aria-hidden="true"><Icon /></span>
        <span className="pipeline-node-copy">
          <strong>{data.label}</strong><small>{t[data.state === "pending" ? "queued" : data.state]}</small>
        </span>
      </button>
      <Handle id="bottom" type="source" position={Position.Bottom} />
      <Handle id="right" type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = { workflow: WorkflowNodeView };
const proOptions = { hideAttribution: true };

export function WorkflowDag({ graph, preview = false, initialHorizontal = false }: { graph: WorkflowGraph; preview?: boolean; initialHorizontal?: boolean }) {
  const t = useCopy();
  const [horizontal, setHorizontal] = useState(initialHorizontal);
  const [flow, setFlow] = useState<ReactFlowInstance<FlowNode, Edge>>();
  const [selectedId, setSelectedId] = useState<string>();
  const trigger = useRef<HTMLButtonElement>(null);
  const inspect = useCallback((id: string, button: HTMLButtonElement) => {
    trigger.current = button;
    setSelectedId(id);
  }, []);
  const selectedNode = graph.nodes.find(node => node.id === selectedId);
  const graphNodes = useMemo(() => graph.nodes.map<FlowNode>(node => ({
    id: node.id, position: node.position, data: { ...node, inspect }, type: "workflow",
  })), [graph.nodes, inspect]);
  const [nodes, setNodes, onNodesChange] = useNodesState(graphNodes);
  useEffect(() => {
    setNodes(previous => {
      const measurements = new Map(previous.map(node => [node.id, node.measured]));
      return graphNodes.map(node => ({ ...node, measured: measurements.get(node.id) }));
    });
  }, [graphNodes, setNodes]);
  const visibleNodes = useMemo(() => horizontal
    ? nodes.map(node => ({ ...node, position: horizontalWorkflowPosition(node.position) }))
    : nodes, [horizontal, nodes]);
  const layoutKey = workflowLayoutKey(visibleNodes);
  useEffect(() => {
    void flow?.fitView(fitOptions);
  }, [flow, layoutKey]);

  const skipped = new Set(graph.nodes.filter(node => node.state === "skipped").map(node => node.id));
  const edges: Edge[] = graph.edges.map(edge => ({
    id: edge.id, source: edge.source, target: edge.target,
    ...workflowEdgeHandles(edge, horizontal),
    type: "smoothstep", label: edge.label,
    className: edge.kind === "artifact" ? "workflow-artifact-edge"
      : skipped.has(edge.target) ? "workflow-skipped-edge" : undefined,
    markerEnd: { type: MarkerType.ArrowClosed, color: "#8a697b" },
    labelBgStyle: { fill: "#faf6f8" },
  }));

  return (
    <div className="workflow-dag" data-preview={preview || undefined} aria-label="Workflow DAG"
      data-orientation={horizontal ? "horizontal" : "vertical"}>
      <ReactFlow nodes={visibleNodes} edges={edges} nodeTypes={nodeTypes} proOptions={proOptions} onNodesChange={onNodesChange}
        onInit={setFlow} fitView fitViewOptions={fitOptions}
        minZoom={.3} nodesDraggable={false} nodesConnectable={false}
        elementsSelectable={false} nodesFocusable={false} preventScrolling={false} zoomOnScroll={false}>
        <Controls showInteractive={false} fitViewOptions={fitOptions}>
          <ControlButton aria-label={t.horizontal} aria-pressed={horizontal}
            title={horizontal ? t.flipDown : t.flipRight}
            onClick={() => setHorizontal(current => !current)}>
            {horizontal ? <ArrowDown aria-hidden="true" /> : <ArrowRight aria-hidden="true" />}
          </ControlButton>
        </Controls>
      </ReactFlow>
      <WorkflowNodeDetails node={selectedNode} onClose={() => setSelectedId(undefined)} restoreFocus={event => {
        if (!trigger.current?.isConnected) return;
        event.preventDefault();
        trigger.current.focus({ preventScroll: true });
      }} />
    </div>
  );
}
