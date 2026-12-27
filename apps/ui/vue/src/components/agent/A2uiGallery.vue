<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { createClient } from "@workbench/api-client";
import { createA2uiSession, type A2uiAction, type A2uiSession } from "@workbench/api-client/a2ui";
import { a2uiMessages, a2uiSources, a2uiState, a2uiTurns, createA2uiPlayback } from "@workbench/api-client/a2ui-gallery";
import type { GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { runLabels } from "@workbench/design-tokens/workspace";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { Message, MessageContent } from "@/components/ui/message";
import { MessageScroller, MessageScrollerContent, MessageScrollerItem, MessageScrollerProvider, MessageScrollerViewport } from "@/components/ui/message-scroller";
import A2uiSurface from "./A2uiSurface.vue";
import ScenarioDetails from "./ScenarioDetails.vue";
import ScenarioControls from "./ScenarioControls.vue";
import MessageResponse from "./MessageResponse.vue";
import ToolTrace from "./ToolTrace.vue";

const props = defineProps<{ active: boolean; step?: number }>();
const emit = defineEmits<{ select: [index: number] }>();
const state = shallowRef<GalleryPlaybackState>({ index: 0, playing: false, items: [], error: "", recording: "empty", scenarios: a2uiTurns, recordings: [] });
const actions = ref<A2uiAction[]>([]);
const surfaces = shallowRef<{ list: ReturnType<A2uiSession["surfaces"]>; errors: string[] }>({ list: [], errors: [] });
const session = createA2uiSession(action => { actions.value = [...actions.value, action]; });
let playback: ReturnType<typeof createA2uiPlayback> | undefined;
let disposed = false;
onMounted(async () => {
  try {
    const sidecar = isTauri() ? await invoke<{ port: number; token: string }>("local_api") : undefined;
    if (disposed) return;
    const client = sidecar ? createClient(`http://127.0.0.1:${sidecar.port}`, sidecar.token, "fake") : createClient("/api");
    playback = createA2uiPlayback(client, value => { state.value = value; }, i => emit("select", i), props.step);
  } catch (error) {
    state.value = { ...state.value, error: String(error) };
  }
});
onUnmounted(() => { disposed = true; playback?.close(); session.dispose(); });
watch(() => props.active, active => { if (!active) playback?.pause(); });
watch(() => props.step, step => {
  if (step !== undefined && step !== state.value.index) playback?.select(step, false, false);
});

const latest = computed(() => state.value.items.at(-1));
const messages = computed(() => a2uiMessages(state.value.items));
watch(messages, value => {
  const before = session.generation;
  session.apply(value);
  // The surfaces were rebuilt, so what the user typed into them is gone with them.
  if (session.generation !== before) actions.value = [];
  surfaces.value = { list: session.surfaces(), errors: session.errors };
}, { immediate: true });
</script>

<template>
  <div class="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
    <section aria-label="A2UI scenarios" class="h-fit space-y-3 rounded-xl border bg-card p-4">
      <ScenarioControls :index="state.index" :scenarios="state.scenarios" :playing="state.playing" :recording="state.recording" :recordings="state.recordings"
        @new-session="playback?.newSession()" @open-recording="playback?.openRecording($event)"
        @select="(i, play) => playback?.select(i, play)" @autoplay-change="auto => playback?.setAutoAdvance(auto)"
        @toggle="auto => state.playing ? playback?.pause() : playback?.play(auto)" />
    </section>
    <section aria-label="A2UI preview" class="min-w-0 overflow-hidden rounded-xl border bg-card">
      <header class="flex items-center justify-between border-b px-4 py-3">
        <h2 :key="state.index" class="scenario-title font-semibold">{{ state.scenarios[state.index].title }}</h2>
        <span v-if="latest" role="status" class="text-sm text-muted-foreground">{{ runLabels[latest.status] }}</span>
      </header>
      <p v-if="state.error" role="alert" class="px-4 py-2 text-sm text-destructive">{{ state.error }}</p>
      <div v-if="surfaces.errors.length" role="alert" class="px-4 py-2 text-sm text-destructive">
        <p v-for="(message, i) in surfaces.errors" :key="i">A2UI message rejected: {{ message }}</p>
      </div>
      <div class="min-w-0 divide-y">
        <section aria-label="Surface" class="min-h-40 min-w-0 p-4">
          <h3 class="mb-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">Surface</h3>
          <A2uiSurface v-for="{ key, surface } in surfaces.list" :key="key" :surface="surface" />
          <p v-if="!surfaces.list.length" class="text-sm text-muted-foreground">
            {{ state.playing ? "Waiting for the agent…" : state.items.length ? "The agent has not shown a surface." : "Select a scenario or press Play to start." }}
          </p>
        </section>
        <section aria-label="Conversation" class="h-80 min-w-0 bg-background">
          <MessageScrollerProvider v-if="state.items.length" auto-scroll>
            <MessageScroller>
              <MessageScrollerViewport>
                <MessageScrollerContent aria-label="Conversation messages" class="gap-5 p-5">
                  <template v-for="run in state.items" :key="run.id">
                    <MessageScrollerItem :message-id="`${run.id}-user`" scroll-anchor>
                      <Message align="end"><MessageContent>
                        <Bubble align="end" variant="muted"><BubbleContent>{{ run.prompt }}</BubbleContent></Bubble>
                      </MessageContent></Message>
                    </MessageScrollerItem>
                    <MessageScrollerItem :message-id="`${run.id}-assistant`">
                      <Message><MessageContent class="gap-3">
                        <ToolTrace v-if="run.tools.length" :tools="run.tools" :results="run.tool_results" />
                        <MessageResponse v-if="run.output" :text="run.output" />
                      </MessageContent></Message>
                    </MessageScrollerItem>
                  </template>
                </MessageScrollerContent>
              </MessageScrollerViewport>
            </MessageScroller>
          </MessageScrollerProvider>
          <p v-else class="p-4 text-sm text-muted-foreground">{{ state.playing ? "Starting conversation…" : "The conversation appears here." }}</p>
        </section>
      </div>
      <section v-if="actions.length" aria-label="Renderer to agent" class="border-t px-4 py-3">
        <h3 class="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Renderer to agent</h3>
        <pre class="overflow-x-auto text-xs" aria-label="Actions sent">{{ JSON.stringify({ version: "1.0", action: actions[actions.length - 1] }, null, 2) }}</pre>
      </section>
      <ScenarioDetails :id="state.scenarios[state.index].id ?? `a2ui.${state.index + 1}`"
        :state="a2uiState(state.items, actions)" :sources="a2uiSources" />
    </section>
  </div>
</template>
