<script setup lang="ts">
import { computed, onMounted, onUnmounted, shallowRef, watch } from "vue";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { createClient, latestTaskRun } from "@workbench/api-client";
import { chatSources, galleryState, createGalleryPlayback, galleryTurns, type GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { runLabels } from "@workbench/design-tokens/workspace";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { Message, MessageContent } from "@/components/ui/message";
import { MessageScroller, MessageScrollerContent, MessageScrollerItem, MessageScrollerProvider, MessageScrollerViewport } from "@/components/ui/message-scroller";
import ScenarioDetails from "./ScenarioDetails.vue";
import ScenarioControls from "./ScenarioControls.vue";
import ChatWorkflow from "./ChatWorkflow.vue";
import MessageResponse from "./MessageResponse.vue";
import ReasoningBlock from "./ReasoningBlock.vue";
import ToolTrace from "./ToolTrace.vue";
import { useCopy } from "./copy";

const t = useCopy();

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
const latest = computed(() => state.value.items.at(-1));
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
        <span v-if="latest" role="status" class="text-sm text-muted-foreground">{{ runLabels[latest.status] }}</span>
      </header>
      <p v-if="state.error" role="alert" class="px-4 py-2 text-sm text-destructive">{{ state.error }}</p>
      <div class="h-96 min-w-0 bg-background">
        <MessageScrollerProvider v-if="state.items.length" auto-scroll>
          <MessageScroller>
            <MessageScrollerViewport>
              <MessageScrollerContent aria-label="Conversation" class="gap-5 p-5">
                <template v-for="run in state.items" :key="run.id">
                  <MessageScrollerItem :message-id="`${run.id}-user`" scroll-anchor>
                    <Message align="end"><MessageContent>
                      <Bubble align="end" variant="muted"><BubbleContent>{{ run.prompt }}</BubbleContent></Bubble>
                    </MessageContent></Message>
                  </MessageScrollerItem>
                  <MessageScrollerItem :message-id="`${run.id}-assistant`">
                    <Message><MessageContent class="gap-3">
                      <ReasoningBlock v-if="run.reasoning || run.reasoning_active" :reasoning="run.reasoning"
                        :streaming="!!run.reasoning_active && run.status === 'running'"
                        :duration-ms="run.reasoning_duration_ms" :t="t" />
                      <ToolTrace v-if="run.tools.length" :tools="run.tools" :results="run.tool_results" />
                      <MessageResponse v-if="run.output" :text="run.output" />
                    </MessageContent></Message>
                  </MessageScrollerItem>
                </template>
              </MessageScrollerContent>
            </MessageScrollerViewport>
          </MessageScroller>
        </MessageScrollerProvider>
        <p v-else class="p-5 text-sm text-muted-foreground">
          {{ state.playing ? "Starting conversation…" : "Select a scenario or press Play to start." }}
        </p>
      </div>
      <ChatWorkflow :run="taskRun" />
      <ScenarioDetails :id="state.scenarios[state.index].id ?? `chat.legacy.${state.index + 1}`"
        :state="galleryState(latest, taskRun)" :sources="chatSources" />
    </section>
  </div>
</template>
