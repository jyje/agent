<script setup lang="ts">
import { useCopy } from "./copy";
import { computed, ref, shallowRef, watch } from "vue";
import { ControlButton, Controls, MarkerType, VueFlow, type Edge, type Node, type VueFlowInstance } from "@xyflow/vue";
import { ArrowDownIcon, ArrowRightIcon } from "@lucide/vue";
import { workflowFit as fitOptions, workflowLayoutKey, horizontalWorkflowPosition, workflowEdgeHandles, type WorkflowGraph, type WorkflowNode } from "@workbench/design-tokens/workflow";
import WorkflowDagNode from "./WorkflowDagNode.vue";
import WorkflowNodeDetails from "./WorkflowNodeDetails.vue";

const props = defineProps<{ graph: WorkflowGraph; preview?: boolean; initialHorizontal?: boolean }>();
type FlowNode = Node<WorkflowNode, "workflow">;
const horizontal = ref(props.initialHorizontal ?? false);
const flow = shallowRef<VueFlowInstance<FlowNode, Edge>>();
const selectedId = ref<string>();
const trigger = shallowRef<HTMLButtonElement>();
const selectedNode = computed(() => props.graph.nodes.find(node => node.id === selectedId.value));

function inspect(id: string, button: HTMLButtonElement) {
  trigger.value = button;
  selectedId.value = id;
}

function restoreFocus(event: Event) {
  if (!trigger.value?.isConnected) return;
  event.preventDefault();
  trigger.value.focus({ preventScroll: true });
}

watch([horizontal, () => workflowLayoutKey(props.graph.nodes)], () => { void flow.value?.fitView(fitOptions); }, { flush: "post" });

const nodes = computed<FlowNode[]>(() => props.graph.nodes.map(node => ({
  id: node.id, data: node, type: "workflow",
  position: horizontal.value ? horizontalWorkflowPosition(node.position) : node.position,
})));
const edges = computed<Edge[]>(() => {
  const skipped = new Set(props.graph.nodes.filter(node => node.state === "skipped").map(node => node.id));
  return props.graph.edges.map(edge => ({
    id: edge.id, source: edge.source, target: edge.target,
    ...workflowEdgeHandles(edge, horizontal.value),
    type: "smoothstep", label: edge.label,
    class: edge.kind === "artifact" ? "workflow-artifact-edge"
      : skipped.has(edge.target) ? "workflow-skipped-edge" : undefined,
    markerEnd: { type: MarkerType.ArrowClosed, color: "#8a697b" },
    labelBgStyle: { fill: "#faf6f8" },
  }));
});
const t = useCopy();
const proOptions = { hideAttribution: true };
</script>

<template>
  <div class="workflow-dag" :data-preview="preview || undefined" aria-label="Workflow DAG"
    :data-orientation="horizontal ? 'horizontal' : 'vertical'">
    <VueFlow :nodes="nodes" :edges="edges" :pro-options="proOptions"
      :min-zoom="0.3" :max-zoom="2" fit-view :fit-view-options="fitOptions"
      :nodes-draggable="false" :nodes-connectable="false" :elements-selectable="false" :nodes-focusable="false"
      :prevent-scrolling="false" :zoom-on-scroll="false" @init="flow = $event">
      <template #node-workflow="{ data }">
        <WorkflowDagNode :node="data" @inspect="inspect(data.id, $event)" />
      </template>
      <Controls :show-interactive="false" :fit-view-options="fitOptions">
        <ControlButton :aria-label="t.horizontal" :aria-pressed="horizontal"
          :title="horizontal ? t.flipDown : t.flipRight"
          @click="horizontal = !horizontal">
          <ArrowDownIcon v-if="horizontal" aria-hidden="true" />
          <ArrowRightIcon v-else aria-hidden="true" />
        </ControlButton>
      </Controls>
    </VueFlow>
    <WorkflowNodeDetails :node="selectedNode" @close="selectedId = undefined" @restore-focus="restoreFocus" />
  </div>
</template>
