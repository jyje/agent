<script setup lang="ts">
import { computed, onMounted, onUnmounted, shallowRef, watch } from "vue";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { createClient, latestTaskRun } from "@workbench/api-client";
import { createGalleryPlayback, galleryTurns, type GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { runLabels } from "@workbench/design-tokens/workspace";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { Button } from "@/components/ui/button";
import { Message, MessageContent } from "@/components/ui/message";
import { MessageScroller, MessageScrollerContent, MessageScrollerItem, MessageScrollerProvider, MessageScrollerViewport } from "@/components/ui/message-scroller";
import ScenarioControls from "./ScenarioControls.vue";
import ChatWorkflow from "./ChatWorkflow.vue";
import ReplyMarkdown from "./ReplyMarkdown.vue";
import ToolTrace from "./ToolTrace.vue";

const props = defineProps<{ active: boolean }>();
const state = shallowRef<GalleryPlaybackState>({ index: 0, playing: false, items: [], error: "", recording: "empty", scenarios: galleryTurns, recordings: [] });
let playback: ReturnType<typeof createGalleryPlayback> | undefined;
let disposed = false;
onMounted(async () => {
  try {
    const sidecar = isTauri() ? await invoke<{ port: number; token: string }>("local_api") : undefined;
    if (disposed) return;
    const client = sidecar ? createClient(`http://127.0.0.1:${sidecar.port}`, sidecar.token, "fake") : createClient("/api");
    playback = createGalleryPlayback(client, value => { state.value = value; });
  } catch (error) {
    state.value = { ...state.value, error: String(error) };
  }
});
onUnmounted(() => { disposed = true; playback?.close(); });
watch(() => props.active, active => { if (!active) playback?.pause(); });
const latest = computed(() => state.value.items.at(-1));
const taskRun = computed(() => latestTaskRun(state.value.items));
const todos = computed(() => taskRun.value?.workflow_tasks ?? taskRun.value?.todos ?? []);
</script>

<template>
  <div class="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
    <section aria-label="Conversation scenarios" class="h-fit space-y-3 rounded-xl border bg-card p-4">
      <ScenarioControls :index="state.index" :count="state.scenarios.length" :playing="state.playing" :recording="state.recording" :recordings="state.recordings"
        @new-session="playback?.newSession()" @open-recording="playback?.openRecording($event)"
        @select="playback?.select($event)" @toggle="state.playing ? playback?.pause() : playback?.play()" />
      <div class="grid gap-1">
        <Button v-for="(turn, position) in state.scenarios" :key="turn.title"
          :variant="position === state.index ? 'secondary' : 'ghost'" :aria-pressed="position === state.index"
          class="h-auto justify-start whitespace-normal text-start"
          @click="playback?.select(position, { autoplay: true })">{{ turn.title }}</Button>
      </div>
    </section>
    <section aria-label="Conversation preview" class="min-w-0 overflow-hidden rounded-xl border bg-card">
      <header class="flex items-center justify-between border-b px-4 py-3">
        <h2 class="font-semibold">{{ state.scenarios[state.index].title }}</h2>
        <span v-if="latest" role="status" class="text-sm text-muted-foreground">{{ runLabels[latest.status] }}</span>
      </header>
      <ChatWorkflow :run="taskRun" />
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
                      <ToolTrace v-if="run.tools.length" :tools="run.tools" :results="run.tool_results" />
                      <ReplyMarkdown v-if="run.output" :text="run.output" />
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
      <details class="border-t px-4 py-3 text-sm">
        <summary class="cursor-pointer font-medium">Agent state</summary>
        <pre aria-label="Agent state data" class="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md bg-muted p-3 text-xs">{{ JSON.stringify(latest ? {
          thread_id: latest.thread_id, run_id: latest.id, status: latest.status,
          revision: latest.revision, tools: latest.tools, todos, workflow_plan: taskRun?.workflow_plan,
        } : { status: "idle", todos: [] }, null, 2) }}</pre>
      </details>
    </section>
  </div>
</template>
