<script setup lang="ts">
import { computed, ref } from "vue";
import { ChevronDownIcon, GitBranchIcon, ListChecksIcon, ListTodoIcon } from "@lucide/vue";
import { workflowProgress, type Run } from "@workbench/api-client";
import { todoSections, type WorkflowGraph } from "@workbench/design-tokens/workflow";
import { Button } from "@/components/ui/button";
import { useCopy } from "./copy";
import TodoDagList from "./TodoDagList.vue";
import WorkflowDag from "./WorkflowDag.vue";

// The to-do list is an artifact pinned above the prompt: a DAG view by default with a Queue list toggle.
const props = defineProps<{ graph: WorkflowGraph; title: string; run?: Run }>();
const t = useCopy();
const open = ref(true);
const view = ref<"list" | "graph">("graph");
const sections = computed(() => todoSections(props.graph));
const progress = computed(() => props.run?.workflow_execution && props.run.model_label ? workflowProgress(props.run, t.value) : "");
function show(next: "list" | "graph") {
  view.value = next;
  open.value = true;
}
</script>

<template>
  <section v-if="graph.nodes.length" class="todo-artifact" :aria-label="title" :data-open="open" :data-view="view"
    :data-plan-revision="run?.workflow_plan?.plan_revision">
    <header>
      <ListTodoIcon aria-hidden="true" />
      <h2>{{ title }}</h2>
      <span class="todo-count">{{ sections.done }}/{{ graph.nodes.length }}</span>
      <div role="group" :aria-label="title" class="todo-actions">
        <Button variant="ghost" size="icon-sm" :aria-label="t.graphView" :data-tooltip="t.graphView" :aria-pressed="view === 'graph'"
          @click="show('graph')"><GitBranchIcon /></Button>
        <Button variant="ghost" size="icon-sm" :aria-label="t.listView" :data-tooltip="t.listView" :aria-pressed="view === 'list'"
          @click="show('list')"><ListChecksIcon /></Button>
        <Button variant="ghost" size="icon-sm" :aria-label="open ? t.collapse : t.expand" :data-tooltip="open ? t.collapse : t.expand"
          :aria-expanded="open" @click="open = !open"><ChevronDownIcon class="todo-chevron" /></Button>
      </div>
    </header>
    <progress :aria-label="t.progress" :max="graph.nodes.length" :value="sections.done" />
    <template v-if="open">
      <WorkflowDag v-if="view === 'graph'" :graph="graph" initial-horizontal />
      <div v-else class="todo-list">
        <TodoDagList :nodes="graph.nodes" :graph="graph" />
      </div>
    </template>
    <p v-if="progress" class="todo-model" role="status" :data-active="!!run?.model_activity">{{ progress }}</p>
  </section>
</template>
