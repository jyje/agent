<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { CircleCheckIcon, CircleDashedIcon, CircleMinusIcon, CircleXIcon } from "@lucide/vue";
import { isTerminal } from "@workbench/api-client";
import {
  createGalleryTests, initialTestState, testReport, testScenarios, testSources, testSummary, type GalleryTests,
} from "@workbench/api-client/gallery-tests";
import { copy } from "@workbench/design-tokens/locale";
import { runLabels } from "@workbench/design-tokens/workspace";
import GalleryConversation from "./GalleryConversation.vue";
import Observability from "./Observability.vue";
import RunMeta from "./RunMeta.vue";
import ScenarioControls from "./ScenarioControls.vue";
import ScenarioDetails from "./ScenarioDetails.vue";
import { useCopy } from "./copy";

const icons = { pending: CircleDashedIcon, passed: CircleCheckIcon, failed: CircleXIcon, skipped: CircleMinusIcon };
const t = useCopy();
const props = defineProps<{ active: boolean; step?: number }>();
const emit = defineEmits<{ select: [index: number] }>();
const state = shallowRef(initialTestState);
const tests = shallowRef<GalleryTests>();
const preview = ref<HTMLElement | null>(null);
const focus = ref<string>();
let disposed = false;

onMounted(async () => {
  try {
    const sidecar = isTauri() ? await invoke<{ port: number; token: string }>("local_api") : undefined;
    if (disposed) return;
    tests.value = createGalleryTests(sidecar ? `http://127.0.0.1:${sidecar.port}` : "/api", value => { state.value = value; }, {
      token: sidecar?.token, navigate: i => emit("select", i), initial: props.step, preview: () => preview.value,
    });
  } catch (error) {
    state.value = { ...state.value, error: String(error) };
  }
});
onUnmounted(() => { disposed = true; tests.value?.close(); });
watch(() => props.active, active => { if (!active) tests.value?.pause(); });
watch(() => props.step, step => {
  if (step !== undefined && step !== state.value.index) tests.value?.select(step, false, false);
});

const summary = computed(() => testSummary(state.value.results));
// The grid reloads when a run in this list changes its status.
const runsKey = computed(() => state.value.items.map(run => `${run.id}:${run.status}`).join());
const workspace = computed(() => ({ locale: "en" as const, ratings: {}, sessions: [{ id: runsKey.value, title: "", runs: [] }] }));

function newSession() {
  focus.value = undefined;
  void tests.value?.newSession();
}
</script>

<template>
  <div class="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
    <section aria-label="Test scenarios" class="h-fit space-y-3 rounded-xl border bg-card p-4">
      <ScenarioControls :index="state.index" :scenarios="state.scenarios" :playing="state.playing" :recording="state.recording" :recordings="state.recordings"
        @new-session="newSession" @open-recording="tests?.openRecording($event)"
        @select="(i, play) => tests?.select(i, play)" @autoplay-change="auto => tests?.setAutoAdvance(auto)"
        @toggle="auto => state.playing ? tests?.pause() : tests?.play(auto)" />
    </section>
    <section aria-label="Test preview" class="min-w-0 overflow-hidden rounded-xl border bg-card">
      <header class="flex items-center justify-between border-b px-4 py-3">
        <h2 :key="state.index" class="scenario-title font-semibold">{{ state.scenarios[state.index].title }}</h2>
        <span v-if="state.current" role="status" class="text-sm text-muted-foreground">{{ runLabels[state.current.status] }}</span>
      </header>
      <p v-if="state.error" role="alert" class="px-4 py-2 text-sm text-destructive">{{ state.error }}</p>
      <div ref="preview" class="h-96 min-w-0 bg-background">
        <GalleryConversation v-if="state.items.length" :state="state">
          <template #footer="{ run }">
            <div v-if="isTerminal(run.status)" class="agent-actions">
              <RunMeta :run="run" :saved-providers="[]" :t="t" @inspect="focus = run.id" />
            </div>
          </template>
        </GalleryConversation>
        <p v-else class="p-5 text-sm text-muted-foreground">
          {{ state.playing ? "Starting test…" : "Press Play to run every test, or New session to run them afresh." }}
        </p>
      </div>
      <section class="test-checks" aria-label="Checks">
        <h3>Checks <span role="status" :data-failed="summary.failed > 0">{{ summary.passed }}/{{ summary.total }} passed{{
          summary.failed ? `, ${summary.failed} failed` : "" }}{{ summary.skipped ? `, ${summary.skipped} skipped` : "" }}</span></h3>
        <div v-for="scenario in testScenarios" :key="scenario.id">
          <h4>{{ scenario.title }}</h4>
          <ul>
            <li v-for="check in scenario.checks" :key="check.id" :data-status="state.results[scenario.id][check.id].status">
              <component :is="icons[state.results[scenario.id][check.id].status]" aria-hidden="true" />
              <span>{{ check.label }}<small v-if="state.results[scenario.id][check.id].detail">{{ state.results[scenario.id][check.id].detail }}</small></span>
              <em>{{ state.results[scenario.id][check.id].status }}</em>
            </li>
          </ul>
        </div>
      </section>
      <ScenarioDetails :id="state.scenarios[state.index].id ?? ''" :state="testReport(state)" :sources="testSources" />
    </section>
    <section aria-label="Test observability" class="test-observability min-w-0 overflow-hidden rounded-xl border bg-card lg:col-span-2">
      <header class="border-b px-4 py-3">
        <h2 class="font-semibold">Test observability</h2>
        <p class="text-sm text-muted-foreground">Only test runs appear here. They stay out of your sessions and Langfuse, and New session clears them.</p>
      </header>
      <Observability v-if="active && tests" :ui="workspace" :api="tests" :t="copy('en', 'vue')" :focus="focus" detached />
    </section>
  </div>
</template>
