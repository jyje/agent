<script setup lang="ts">
import { computed } from "vue";
import type { Run } from "@workbench/api-client";
import { chatWorkflow } from "@workbench/design-tokens/workflow";
import { useCopy } from "./copy";
import TodoArtifact from "./TodoArtifact.vue";

const props = defineProps<{ run?: Run }>();
const graph = computed(() => chatWorkflow(props.run));
const t = useCopy();
</script>

<template>
  <TodoArtifact :graph="graph" :title="t.todos" :run="run" />
</template>
