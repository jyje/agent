<script setup lang="ts">
import { computed, ref } from "vue";
import {
  ChevronDownIcon, CircleCheckIcon, CircleDotIcon, CircleHelpIcon, CircleIcon, CircleSlashIcon, CircleXIcon,
  GitBranchIcon, ListChecksIcon, ListTodoIcon,
} from "@lucide/vue";
import { workflowProgress, type Run } from "@workbench/api-client";
import { todoSections, type WorkflowGraph, type WorkflowNode } from "@workbench/design-tokens/workflow";
import { Button } from "@/components/ui/button";
import {
  Trace, TraceCollapsible, TraceCollapsibleContent, TraceCollapsibleTrigger, TraceDescription, TraceIcon, TraceLine, TraceTitle,
} from "@/components/ui/trace";
import { useCopy } from "./copy";
import WorkflowDag from "./WorkflowDag.vue";

// The to-do list is an artifact pinned above the prompt: a Queue list with a DAG view of the same tasks.
const props = defineProps<{ graph: WorkflowGraph; title: string; run?: Run }>();
const t = useCopy();
const open = ref(true);
const view = ref<"list" | "graph">("list");
const sections = computed(() => todoSections(props.graph));
const progress = computed(() => props.run?.workflow_execution && props.run.model_label ? workflowProgress(props.run, t.value) : "");
const icons = {
  pending: CircleIcon, running: CircleDotIcon, waiting: CircleHelpIcon, done: CircleCheckIcon,
  skipped: CircleSlashIcon, cancelled: CircleSlashIcon, rejected: CircleXIcon, failed: CircleXIcon,
} as const;
function lineStatus(state: WorkflowNode["state"]) {
  if (state === "running" || state === "waiting") return "running";
  if (state === "failed" || state === "rejected") return "error";
  return undefined;
}
const label = (node: WorkflowNode) => t.value[node.state === "pending" ? "queued" : node.state];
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
        <Button variant="ghost" size="icon-sm" :aria-label="t.listView" :title="t.listView" :aria-pressed="view === 'list'"
          @click="show('list')"><ListChecksIcon /></Button>
        <Button variant="ghost" size="icon-sm" :aria-label="t.graphView" :title="t.graphView" :aria-pressed="view === 'graph'"
          @click="show('graph')"><GitBranchIcon /></Button>
        <Button variant="ghost" size="icon-sm" :aria-label="open ? t.collapse : t.expand" :title="open ? t.collapse : t.expand"
          :aria-expanded="open" @click="open = !open"><ChevronDownIcon class="todo-chevron" /></Button>
      </div>
    </header>
    <progress :aria-label="t.progress" :max="graph.nodes.length" :value="sections.done" />
    <template v-if="open">
      <WorkflowDag v-if="view === 'graph'" :graph="graph" initial-horizontal />
      <Trace v-else class="todo-list">
        <template v-for="section in [
          { key: 'left', label: t.toDo, icon: ListTodoIcon, nodes: sections.left, defaultOpen: true },
          { key: sections.left.length ? 'partial' : 'all', label: t.completed, icon: ListChecksIcon,
            nodes: sections.finished, defaultOpen: !sections.left.length },
        ]" :key="section.key">
          <TraceCollapsible v-if="section.nodes.length" :default-open="section.defaultOpen">
            <TraceCollapsibleTrigger>
              <TraceLine>
                <TraceIcon><component :is="section.icon" /></TraceIcon>
                <TraceTitle>{{ section.label }}</TraceTitle>
                <TraceDescription>{{ section.nodes.length }}</TraceDescription>
              </TraceLine>
            </TraceCollapsibleTrigger>
            <TraceCollapsibleContent>
              <Trace>
                <template v-for="node in section.nodes" :key="node.id">
                  <!-- A finished task keeps its output, so the list doubles as evidence of what ran. -->
                  <TraceCollapsible v-if="node.artifacts?.length">
                    <TraceCollapsibleTrigger>
                      <TraceLine :status="lineStatus(node.state)" :data-state="node.state">
                        <TraceIcon><component :is="icons[node.state]" /></TraceIcon>
                        <TraceTitle>{{ node.label }}</TraceTitle>
                        <TraceDescription>{{ label(node) }}</TraceDescription>
                      </TraceLine>
                    </TraceCollapsibleTrigger>
                    <TraceCollapsibleContent>
                      <figure v-for="file in node.artifacts" :key="file.name" class="todo-output">
                        <figcaption>{{ file.name }}</figcaption>
                        <pre>{{ file.content }}</pre>
                      </figure>
                    </TraceCollapsibleContent>
                  </TraceCollapsible>
                  <TraceLine v-else :status="lineStatus(node.state)" :data-state="node.state">
                    <TraceIcon><component :is="icons[node.state]" /></TraceIcon>
                    <TraceTitle>{{ node.label }}</TraceTitle>
                    <TraceDescription>{{ label(node) }}</TraceDescription>
                  </TraceLine>
                </template>
              </Trace>
            </TraceCollapsibleContent>
          </TraceCollapsible>
        </template>
      </Trace>
    </template>
    <p v-if="progress" class="todo-model" role="status" :data-active="!!run?.model_activity">{{ progress }}</p>
  </section>
</template>
