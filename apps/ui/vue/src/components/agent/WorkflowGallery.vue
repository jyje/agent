<script setup lang="ts">
import { computed, onMounted, onUnmounted, shallowRef, watch } from "vue";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { galleryState } from "@workbench/api-client/gallery-playback";
import { createClient } from "@workbench/api-client";
import { createWorkflowGalleryPlayback, plannedWorkflowPreview, reviewDecision, type WorkflowGalleryState } from "@workbench/api-client/workflow-gallery-playback";
import { liveWorkflow, plannedWorkflowScenarioId, workflowScenarios, workflowSources, type WorkflowScenarioId } from "@workbench/design-tokens/workflow";
import { downloadWorkflowTrace } from "@workbench/design-tokens/workflow-replay";
import { Button } from "@/components/ui/button";
import GalleryConversation from "./GalleryConversation.vue";
import ScenarioDetails from "./ScenarioDetails.vue";
import ScenarioControls from "./ScenarioControls.vue";
import TodoArtifact from "./TodoArtifact.vue";
import { useCopy } from "./copy";

const props = defineProps<{ id?: WorkflowScenarioId; active: boolean }>();
const emit = defineEmits<{ select: [index: number] }>();
const t = useCopy();
const initial = (id: WorkflowScenarioId) => workflowScenarios.findIndex(item => item.id === id);
const plannedIndex = initial(plannedWorkflowScenarioId);
const state = shallowRef<WorkflowGalleryState>({ index: props.id ? initial(props.id) : 0, playing: false, frames: [], items: [], seek: 0, recording: "empty", error: "", recordings: [] });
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
  playback = createWorkflowGalleryPlayback(props.id ? initial(props.id) : undefined, workflowScenarios, client,
    value => { state.value = value; }, index => emit("select", index));
});
onUnmounted(() => playback?.close());
watch(() => props.active, active => { if (!active) playback?.pause(); });
watch(() => props.id, id => {
  if (!id) return;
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
      <ScenarioControls :index="state.index" :scenarios="workflowScenarios" :playing="state.playing" :recording="state.recording" :recordings="state.recordings"
        @new-session="playback?.newSession()" @open-recording="playback?.openRecording($event)"
        @select="(i, play) => playback?.select(i, play)" @autoplay-change="auto => playback?.setAutoAdvance(auto)"
        @toggle="auto => state.playing ? playback?.pause() : playback?.play(auto)" />
    </section>
    <section class="min-w-0 rounded-xl border bg-card" aria-labelledby="workflow-preview-title">
      <div class="space-y-4 p-4 sm:p-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="space-y-1">
            <h2 id="workflow-preview-title" :key="selected.id" class="scenario-title font-semibold">{{ selected.title }}</h2>
            <p class="text-sm text-muted-foreground">{{ selected.summary }}</p>
          </div>
          <Button variant="outline" size="sm" :disabled="!state.frames.length" @click="download">Download OTLP JSON</Button>
        </div>
        <p v-if="state.error" role="alert" class="text-sm text-destructive">{{ state.error }}</p>
      </div>
      <TodoArtifact :graph="graph" :title="t.workflowSteps" :run="state.current" />
      <section aria-label="Conversation" class="h-80 min-w-0 border-t bg-background">
        <GalleryConversation v-if="state.items.length" :state="state">
          <template #footer="{ run }">
            <p v-if="reviewDecision(run)" class="text-sm text-muted-foreground">{{ reviewDecision(run) }}</p>
          </template>
        </GalleryConversation>
        <p v-else class="p-4 text-sm text-muted-foreground">{{ state.playing ? "Starting conversation…" : "The conversation appears here." }}</p>
      </section>
      <ScenarioDetails :id="selected.id" :state="galleryState(state.current)" :sources="Object.values(workflowSources)" />
    </section>
  </div>
</template>
