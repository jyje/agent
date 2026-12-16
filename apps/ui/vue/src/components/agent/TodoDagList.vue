<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  CircleCheckIcon, CircleDotIcon, CircleHelpIcon, CircleIcon, CircleSlashIcon, CircleXIcon,
} from "@lucide/vue";
import {
  todoDagPaths, todoDagRail, type WorkflowGraph, type WorkflowNode,
} from "@workbench/design-tokens/workflow";
import {
  Trace, TraceCollapsible, TraceCollapsibleContent, TraceCollapsibleTrigger, TraceDescription, TraceIcon, TraceLine, TraceTitle,
} from "@/components/ui/trace";
import { useCopy } from "./copy";

const props = defineProps<{ nodes: WorkflowNode[]; graph: WorkflowGraph }>();
const t = useCopy();
const container = ref<HTMLElement>();
const centers = ref<number[]>([]);
const height = ref(1);

const icons = {
  pending: CircleIcon, running: CircleDotIcon, waiting: CircleHelpIcon, done: CircleCheckIcon,
  skipped: CircleSlashIcon, cancelled: CircleSlashIcon, rejected: CircleXIcon, failed: CircleXIcon,
} as const;

function lineStatus(state: WorkflowNode["state"]) {
  if (state === "running" || state === "waiting") return "running";
  if (state === "failed" || state === "rejected") return "error";
  return undefined;
}

const label = (node: WorkflowNode) => node.blocked ? t.value.blocked : t.value[node.state === "pending" ? "queued" : node.state];
const rail = computed(() => todoDagRail(props.nodes, props.graph));
const paths = computed(() => todoDagPaths(rail.value, centers.value));

function depsFor(node: WorkflowNode) {
  if (rail.value.laneCount) return rail.value.externalDependencies.get(node.id) ?? [];
  return node.dependencies ?? [];
}

let frame = 0;
function measure() {
  const el = container.value;
  if (!el || !rail.value.laneCount) {
    centers.value = [];
    return;
  }
  const baseTop = el.getBoundingClientRect().top;
  const next: number[] = [];
  for (const row of el.querySelectorAll<HTMLElement>("[data-dag-row]")) {
    const index = Number(row.dataset.dagRow);
    const icon = row.querySelector<HTMLElement>("[data-slot='trace-icon']") ?? row;
    const rect = icon.getBoundingClientRect();
    if (rect.height > 0) next[index] = rect.top + rect.height / 2 - baseTop;
  }
  centers.value = next;
  height.value = Math.max(1, el.scrollHeight);
}

function scheduleMeasure() {
  cancelAnimationFrame(frame);
  frame = requestAnimationFrame(measure);
}

let observer: ResizeObserver | undefined;
onMounted(() => {
  void nextTick(scheduleMeasure);
  if (typeof ResizeObserver !== "undefined" && container.value) {
    observer = new ResizeObserver(scheduleMeasure);
    observer.observe(container.value);
  }
});
onBeforeUnmount(() => {
  cancelAnimationFrame(frame);
  observer?.disconnect();
});
watch(() => [props.nodes, props.graph.edges], () => { void nextTick(scheduleMeasure); }, { flush: "post" });
</script>

<template>
  <div ref="container" class="todo-dag-list" :data-has-dag="rail.laneCount > 0 || undefined"
    :style="rail.railWidth ? { '--dag-rail-width': `${rail.railWidth}px` } : undefined">
    <svg v-if="rail.laneCount && paths.length" class="todo-dag-rail" aria-hidden="true"
      :width="rail.railWidth" :height="height" :viewBox="`0 0 ${rail.railWidth} ${height}`">
      <g v-for="edge in paths" :key="edge.id">
        <path class="todo-dag-edge" :d="edge.line" :data-kind="edge.kind" :data-skipped="edge.skipped || undefined" />
        <path class="todo-dag-arrow" :d="edge.arrow" :data-kind="edge.kind" :data-skipped="edge.skipped || undefined" />
      </g>
    </svg>
    <Trace>
      <template v-for="(node, index) in nodes" :key="node.id">
        <!-- A finished task keeps its output, so the list doubles as evidence of what ran. -->
        <TraceCollapsible v-if="node.artifacts?.length">
          <TraceCollapsibleTrigger>
            <TraceLine :data-dag-row="index" :status="lineStatus(node.state)" :data-state="node.state"
              :data-blocked="node.blocked || undefined">
              <TraceIcon><component :is="icons[node.state]" /></TraceIcon>
              <TraceTitle>{{ node.label }}</TraceTitle>
              <TraceDescription>{{ label(node) }}</TraceDescription>
            </TraceLine>
          </TraceCollapsibleTrigger>
          <TraceCollapsibleContent>
            <p v-if="depsFor(node).length" class="todo-deps">{{ t.dependsOn }}: {{ depsFor(node).join(", ") }}</p>
            <figure v-for="file in node.artifacts" :key="file.name" class="todo-output">
              <figcaption>{{ file.name }}</figcaption>
              <pre>{{ file.content }}</pre>
            </figure>
          </TraceCollapsibleContent>
        </TraceCollapsible>
        <template v-else>
          <TraceLine :data-dag-row="index" :status="lineStatus(node.state)" :data-state="node.state"
            :data-blocked="node.blocked || undefined">
            <TraceIcon><component :is="icons[node.state]" /></TraceIcon>
            <TraceTitle>{{ node.label }}</TraceTitle>
            <TraceDescription>{{ label(node) }}</TraceDescription>
          </TraceLine>
          <p v-if="depsFor(node).length" class="todo-deps">{{ t.dependsOn }}: {{ depsFor(node).join(", ") }}</p>
        </template>
      </template>
    </Trace>
  </div>
</template>
