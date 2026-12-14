<script setup lang="ts">
import { computed, onMounted, onUnmounted, shallowRef, watch } from "vue";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { createClient } from "@workbench/api-client";
import { createWorkflowGalleryPlayback, plannedWorkflowPreview, type WorkflowGalleryState } from "@workbench/api-client/workflow-gallery-playback";
import { liveWorkflow, plannedWorkflowScenarioId, workflowScenarios, workflowSources, type WorkflowScenarioId } from "@workbench/design-tokens/workflow";
import { downloadWorkflowTrace } from "@workbench/design-tokens/workflow-replay";
import { Button } from "@/components/ui/button";
import ScenarioControls from "./ScenarioControls.vue";
import WorkflowDag from "./WorkflowDag.vue";

const props = defineProps<{ id: WorkflowScenarioId; active: boolean }>();
const emit = defineEmits<{ select: [id: WorkflowScenarioId] }>();
const initial = (id: WorkflowScenarioId) => workflowScenarios.findIndex(item => item.id === id);
const plannedIndex = initial(plannedWorkflowScenarioId);
const state = shallowRef<WorkflowGalleryState>({ index: initial(props.id), playing: false, frames: [], recording: "empty", error: "", recordings: [] });
const selected = computed(() => workflowScenarios[state.value.index]);
const graph = computed(() => liveWorkflow(state.value.current ?? (state.value.index === plannedIndex ? plannedWorkflowPreview : { status: "running", workflow_nodes: { draft: "pending" } })));
let playback: ReturnType<typeof createWorkflowGalleryPlayback> | undefined;
let api: Promise<ReturnType<typeof createClient>> | undefined;
function client() {
  return api ??= isTauri()
    ? invoke<{ port: number; token: string }>("local_api").then(({ port, token }) => createClient(`http://127.0.0.1:${port}`, token))
    : Promise.resolve(createClient("/api"));
}
onMounted(() => {
  playback = createWorkflowGalleryPlayback(initial(props.id), workflowScenarios.length, plannedIndex, client,
    value => { state.value = value; }, index => emit("select", workflowScenarios[index].id));
});
onUnmounted(() => playback?.close());
watch(() => props.active, active => { if (!active) playback?.pause(); });
watch(() => props.id, id => {
  const index = initial(id);
  if (index !== state.value.index) playback?.select(index, false, false);
});
function download() {
  const scenario = selected.value.id;
  downloadWorkflowTrace(scenario, state.value.frames.map((run, index) => ({
    at: index * 180, scenario, graph: liveWorkflow(run),
  })));
}
</script>

<template>
  <div class="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
    <section aria-label="Workflow scenarios" class="h-fit space-y-3 rounded-xl border bg-card p-4">
      <ScenarioControls :index="state.index" :count="workflowScenarios.length" :playing="state.playing" :recording="state.recording" :recordings="state.recordings"
        @new-session="playback?.newSession()" @open-recording="playback?.openRecording($event)"
        @select="playback?.select($event)" @toggle="state.playing ? playback?.pause() : playback?.play()" />
      <div class="grid gap-1">
        <Button v-for="(scenario, index) in workflowScenarios" :key="scenario.id"
          :variant="state.index === index ? 'secondary' : 'ghost'" :aria-pressed="state.index === index"
          :data-scenario-id="scenario.id" class="h-auto justify-start whitespace-normal text-start"
          @click="playback?.select(index, true)">{{ scenario.title }}</Button>
      </div>
    </section>
    <section class="min-w-0 space-y-4 rounded-xl border bg-card p-4 sm:p-6" aria-labelledby="workflow-preview-title">
      <h2 id="workflow-preview-title" class="font-semibold">{{ selected.title }}</h2>
      <p class="text-sm text-muted-foreground">{{ selected.summary }}</p>
      <p v-if="state.error" role="alert" class="text-sm text-destructive">{{ state.error }}</p>
      <WorkflowDag :graph="graph" preview />
      <div class="flex flex-wrap items-center gap-3">
        <Button variant="outline" size="sm" :disabled="!state.frames.length" @click="download">Download OTLP JSON</Button>
        <code class="text-xs text-muted-foreground">{{ selected.id }}</code>
      </div>
      <details>
        <summary class="cursor-pointer text-sm font-medium">Source paths</summary>
        <ul class="mt-2 space-y-1 text-xs text-muted-foreground">
          <li v-for="path in workflowSources" :key="path"><code class="break-all">{{ path }}</code></li>
        </ul>
      </details>
    </section>
  </div>
</template>
