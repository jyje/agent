<script setup lang="ts">
import { computed, onMounted, onUnmounted, shallowRef, watch } from "vue";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { createClient, latestTaskRun } from "@workbench/api-client";
import { chatSources, galleryState, createGalleryPlayback, galleryTurns, type GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { runLabels } from "@workbench/design-tokens/workspace";
import ScenarioDetails from "./ScenarioDetails.vue";
import ScenarioControls from "./ScenarioControls.vue";
import ChatWorkflow from "./ChatWorkflow.vue";
import GalleryConversation from "./GalleryConversation.vue";

const props = defineProps<{ active: boolean; step?: number }>();
const emit = defineEmits<{ select: [index: number] }>();
const state = shallowRef<GalleryPlaybackState>({ index: 0, playing: false, items: [], error: "", recording: "empty", scenarios: galleryTurns, recordings: [] });
let playback: ReturnType<typeof createGalleryPlayback> | undefined;
let disposed = false;
onMounted(async () => {
  try {
    const sidecar = isTauri() ? await invoke<{ port: number; token: string }>("local_api") : undefined;
    if (disposed) return;
    const client = sidecar ? createClient(`http://127.0.0.1:${sidecar.port}`, sidecar.token, "fake") : createClient("/api");
    playback = createGalleryPlayback(client, value => { state.value = value; }, i => emit("select", i), props.step);
  } catch (error) {
    state.value = { ...state.value, error: String(error) };
  }
});
onUnmounted(() => { disposed = true; playback?.close(); });
watch(() => props.active, active => { if (!active) playback?.pause(); });
watch(() => props.step, step => {
  if (step !== undefined && step !== state.value.index) playback?.select(step, false, false);
});
const taskRun = computed(() => latestTaskRun(state.value.items));
</script>

<template>
  <div class="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
    <section aria-label="Conversation scenarios" class="h-fit space-y-3 rounded-xl border bg-card p-4">
      <ScenarioControls :index="state.index" :scenarios="state.scenarios" :playing="state.playing" :recording="state.recording" :recordings="state.recordings"
        @new-session="playback?.newSession()" @open-recording="playback?.openRecording($event)"
        @select="(i, play) => playback?.select(i, play)" @autoplay-change="auto => playback?.setAutoAdvance(auto)"
        @toggle="auto => state.playing ? playback?.pause() : playback?.play(auto)" />
    </section>
    <section aria-label="Conversation preview" class="min-w-0 overflow-hidden rounded-xl border bg-card">
      <header class="flex items-center justify-between border-b px-4 py-3">
        <h2 :key="state.index" class="scenario-title font-semibold">{{ state.scenarios[state.index].title }}</h2>
        <span v-if="state.current" role="status" class="text-sm text-muted-foreground">{{ runLabels[state.current.status] }}</span>
      </header>
      <p v-if="state.error" role="alert" class="px-4 py-2 text-sm text-destructive">{{ state.error }}</p>
      <div class="h-96 min-w-0 bg-background">
        <GalleryConversation v-if="state.items.length" :state="state" />
        <p v-else class="p-5 text-sm text-muted-foreground">
          {{ state.playing ? "Starting conversation…" : "Select a scenario or press Play to start." }}
        </p>
      </div>
      <ChatWorkflow :run="taskRun" />
      <ScenarioDetails :id="state.scenarios[state.index].id ?? `chat.legacy.${state.index + 1}`"
        :state="galleryState(state.items.at(-1), taskRun)" :sources="chatSources" />
    </section>
  </div>
</template>
