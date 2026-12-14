<script setup lang="ts">
import { useCopy } from "./copy";
import { computed } from "vue";
import { workflowProgress, type Run } from "@workbench/api-client";
import { chatWorkflow } from "@workbench/design-tokens/workflow";

import WorkflowDag from "./WorkflowDag.vue";

const props = defineProps<{ run?: Run }>();
const graph = computed(() => chatWorkflow(props.run));
const t = useCopy();
</script>

<template>
  <section v-if="graph.nodes.length" class="chat-workflow" aria-label="Chat workflow" :data-plan-revision="run?.workflow_plan?.plan_revision">
    <details class="mb-2 text-sm">
      <summary class="cursor-pointer font-medium">{{ t.todos }} ({{ graph.nodes.length }})</summary>
      <ol class="mt-2 list-decimal space-y-1 ps-5">
        <li v-for="node in graph.nodes" :key="node.id">{{ node.label }} · {{ t[node.state === "pending" ? "queued" : node.state] }}</li>
      </ol>
    </details>
    <div v-if="run?.workflow_execution && run.model_label" class="model-meter" :data-active="!!run.model_activity">
      <span>{{ workflowProgress(run, t) }}</span>
      <progress :aria-label="t.progress" :max="graph.nodes.length" :value="graph.nodes.filter(node => node.state === 'done').length" />
    </div>
    <WorkflowDag :graph="graph" initial-horizontal />
  </section>
</template>
