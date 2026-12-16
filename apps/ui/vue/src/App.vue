<script setup lang="ts">
import { workbenchCopy } from "@/components/agent/copy";
import { computed, provide, onMounted, onUnmounted, ref, shallowRef, watch, type VNode } from "vue";
import { type Run, executedTasks, isTerminal, latestTaskRun, workflowProgress, workflowApprovalText, type Kind, type WorkbenchState } from "@workbench/api-client";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { PanelLeft, Keyboard, Activity, Settings, ThumbsUp, ThumbsDown, ListChecks, WholeWord, ArrowUpIcon, GitBranchIcon, LayoutGridIcon, PlusIcon, SparklesIcon } from "@lucide/vue";
import { chatSuggestions, pushWorkbenchView, workbenchView, workspaceModes, type WorkbenchView } from "@workbench/design-tokens/workspace";
import { liveWorkflow } from "@workbench/design-tokens/workflow";
import { authLocked, reconnectNotice, reconnecting, inference, createPersonal, defaults, type Personal } from "@workbench/api-client/personal";
import { copy, exampleHint } from "@workbench/design-tokens/locale";
import ModelPicker from "@/components/agent/ModelPicker.vue";
import ModelSettings from "@/components/agent/ModelSettings.vue";
import Observability from "@/components/agent/Observability.vue";
import Gallery from "@/components/agent/Gallery.vue";
import ChatWorkflow from "@/components/agent/ChatWorkflow.vue";
import ToolTrace from "@/components/agent/ToolTrace.vue";
import WorkflowDag from "@/components/agent/WorkflowDag.vue";
import ReplyMarkdown from "@/components/agent/ReplyMarkdown.vue";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { Button } from "@/components/ui/button";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from "@/components/ui/input-group";
import { Message, MessageContent } from "@/components/ui/message";
import {
  MessageScroller, MessageScrollerButton, MessageScrollerContent, MessageScrollerItem,
  MessageScrollerProvider, MessageScrollerViewport,
} from "@/components/ui/message-scroller";

const rail = ref(!matchMedia("(max-width: 760px)").matches);
const suggestionIcons = [SparklesIcon, GitBranchIcon, ListChecks, WholeWord];

const viewIcons = { chat: SparklesIcon, pipeline: GitBranchIcon, observe: Activity, gallery: LayoutGridIcon } as const;

const state = ref<WorkbenchState>({ history: [], busy: false, connected: true, error: "" });
let workbench: Personal | undefined;
const ui = shallowRef(defaults);
const settings = ref(false);
const view = ref<WorkbenchView>(workbenchView(new URL(location.href)) ?? "chat");
const inspectId = ref("");
const t = computed(() => copy(ui.value.locale, isTauri() ? "tauri" : "vue"));
provide(workbenchCopy, t);
watch(() => ui.value.locale, locale => { document.documentElement.lang = locale; }, { immediate: true });
// Every sidebar view renders in the main column, so the sidebar stays in place.
function show(target: WorkbenchView) {
  if (target === "chat" || target === "pipeline") {
    if (target === "chat" && ui.value.model.provider === "none") workbench?.choose(defaults.model);
    kind.value = target;
  }
  view.value = target;
  pushWorkbenchView(target, isTauri());
}
function observe(run = state.value.run ?? allRuns.value.at(-1)) {
  if (run) inspectId.value = run.id;
  show("observe");
}
// A run owns its runtime, so leave Deep Agents or Workflow only after it finishes.
const locked = (target: WorkbenchView) => (target === "chat" || target === "pipeline") &&
  (state.value.busy || active.value) && state.value.run?.kind !== target;
function syncView() { view.value = workbenchView(new URL(location.href)) ?? (view.value === "gallery" ? kind.value : view.value); }
const ready = ref(false);
const startupError = ref("");
const starting = ref(false);

async function connect() {
  starting.value = true;
  startupError.value = "";
  try {
    const connection = isTauri()
      ? await invoke<{ port: number; token: string }>("local_api")
      : undefined;
    const url = connection ? `http://127.0.0.1:${connection.port}` : "/api";
    const headers = connection ? { Authorization: `Bearer ${connection.token}` } : undefined;
    for (let attempt = 0; attempt < 20; attempt++) {
      const response = await fetch(`${url}/health`, {
        headers,
        signal: AbortSignal.timeout(1500),
      }).catch(() => undefined);
      if (response?.ok) {
        workbench = createPersonal(url, value => { state.value = value; }, value => { ui.value = value; }, connection?.token);
        ready.value = true;
        return;
      }
      await new Promise(resolve => setTimeout(resolve, 250));
    }
    throw new Error("The local FastAPI server did not respond.");
  } catch (error) {
    startupError.value = String(error);
  } finally {
    starting.value = false;
  }
}

const kind = ref<Kind>("chat");
const prompt = ref("");

const composer = ref<HTMLFormElement>();
const mode = computed(() => workspaceModes[kind.value]);
const active = computed(() => !!state.value.run && !isTerminal(state.value.run.status));
const taskRun = computed(() => latestTaskRun(timeline.value));
const currentRun = computed(() => state.value.run?.kind === kind.value ? state.value.run : undefined);
const allRuns = computed(() => {
  const { history, run } = state.value;
  return run ? [...history, run] : history;
});
const timeline = computed(() => allRuns.value.filter(item => item.kind === kind.value));
const chatSessions = computed(() => ui.value.sessions.filter(session => session.kind !== "pipeline"));

onMounted(() => {
  void connect();
  window.addEventListener("popstate", syncView);
});
onUnmounted(() => {
  window.removeEventListener("popstate", syncView);
  workbench?.close();
});

const canSend = computed(() => ready.value && !authLocked(ui.value) && !ui.value.reconnect && !state.value.busy && !active.value && !!prompt.value.trim());
watch(() => state.value.run?.id, () => {
  const run = state.value.run;
  if (!run) return;
  kind.value = run.kind;
  if (view.value === "chat" || view.value === "pipeline") view.value = run.kind;
});
watch(view, value => { document.title = value === "gallery" ? "Gallery | Agent Orbit" : "Agent Orbit"; }, { immediate: true });

async function send() {
  if (canSend.value && await workbench?.start(kind.value, prompt.value)) prompt.value = "";
}

function newSession() {
  workbench?.reset();
  prompt.value = "";
  show("chat");
}

function openSession(id: string) {
  prompt.value = "";
  show("chat");
  void workbench?.open(id);
}

function useExample(text: string) {
  prompt.value = text;
  composer.value?.querySelector("textarea")?.focus();
}

function onComposerKey(event: KeyboardEvent) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (canSend.value) (event.target as HTMLTextAreaElement).form?.requestSubmit();
  }
}
</script>

<template>
  <main class="workbench" :data-rail="rail">
    <aside id="navigation" :inert="!rail" class="workbench-rail flex flex-col gap-3 px-4 py-3 min-[761px]:gap-5 min-[761px]:px-5 min-[761px]:py-6">
      <h1 class="workbench-brand">
        <span class="workbench-logo" aria-hidden="true" /> Agent Orbit
      </h1>
      <nav class="workbench-nav" :aria-label="t.views">
        <Button variant="ghost" class="workbench-mode" :aria-current="view === 'chat' ? 'page' : undefined"
          :disabled="locked('chat')" @click="show('chat')">
          <SparklesIcon /> {{ t.chat }}
        </Button>
        <div class="orbit-tree" role="group" :aria-label="t.recent">
          <Button variant="ghost" class="orbit-tree-new" :disabled="!ready || state.busy || active" @click="newSession">
            <PlusIcon /> {{ t.newSession }}
          </Button>
          <div class="orbit-history">
            <Button v-for="session in chatSessions" :key="session.id" variant="ghost" :title="session.title"
              :data-status="session.status"
              :aria-current="view === 'chat' && session.id === currentRun?.thread_id" :disabled="state.busy || active"
              @click="openSession(session.id)">
              <span>{{ session.title }}</span><small>{{ session.runs.length }}</small>
            </Button>
          </div>
        </div>
        <Button v-for="target in (['pipeline', 'observe', 'gallery'] as const)" :key="target" variant="ghost" class="workbench-mode"
          :aria-current="view === target ? 'page' : undefined" :disabled="locked(target)"
          @click="target === 'observe' ? observe() : show(target)">
          <component :is="viewIcons[target]" /> {{ t[target] }}
        </Button>
      </nav>
      <div class="orbit-bottom">
        <Button variant="ghost" class="workbench-mode" @click="settings = true"><Settings />{{ t.settings }}</Button>
      </div>
    </aside>
    <ModelSettings :ui="ui" :api="workbench" :t="t" :open="settings"
      :disabled="!ready || state.busy || active" @close="settings = false" />

    <section class="workbench-column">
      <header class="workbench-top">
        <Button variant="ghost" size="icon" :aria-label="t.toggle" :aria-expanded="rail"
          aria-controls="navigation" @click="rail = !rail"><PanelLeft /></Button>
        <div class="workbench-current"><component :is="viewIcons[view]" aria-hidden="true" /> {{ t[view] }}</div>
        <span v-if="currentRun && (view === 'chat' || view === 'pipeline')" class="workbench-status" :data-status="currentRun.status" role="status">{{ t[currentRun.status] }}</span>
        <Button variant="ghost" size="icon" :aria-label="t.shortcuts" popovertarget="shortcuts"><Keyboard /></Button>
        <div id="shortcuts" popover="auto" class="workbench-keys">
          <strong>{{ t.shortcuts }}</strong>
          <p>{{ t.sendKey }} <kbd>Enter</kbd></p>
          <p>{{ t.newline }} <kbd>Shift + Enter</kbd></p>
        </div>
      </header>
      <div v-if="view === 'observe'" class="workbench-page">
        <Observability :ui="ui" :api="workbench" :t="t" :timeline="allRuns" :run="allRuns.find(r => r.id === inspectId)"
          :disabled="!ready || state.busy || active" @inspect="observe" @opened="show(state.run?.kind ?? kind)" />
      </div>
      <div v-else-if="view === 'gallery'" class="workbench-page">
        <Gallery />
      </div>
      <div v-else class="workbench-body" :data-mode="kind">
        <div class="workbench-flow" :data-empty="ready && !timeline.length">
          <ChatWorkflow v-if="kind === 'chat'" :run="taskRun" />
          <MessageScrollerProvider auto-scroll>
            <div class="min-h-0 flex-1">
              <div v-if="!ready" class="grid h-full place-content-center gap-3 px-6 text-center" role="status">
                <p>{{ startupError || t.startup }}</p>
                <Button v-if="startupError" variant="outline" :disabled="starting" @click="connect">{{ t.retryConnection }}</Button>
              </div>
              <div v-else-if="!timeline.length" class="workbench-empty">
                <div class="workbench-welcome">
                  <span class="workbench-orbit" aria-hidden="true">
                    <i v-for="n in 36" :key="n" :style="{ transform: `rotate(${(n - 1) * 5}deg)` }" />
                  </span>
                  <h2 class="workbench-heading">{{ kind === "chat" ? t.welcome : t.workflowTitle }}</h2>
                </div>
              </div>
              <MessageScroller v-else>
                <MessageScrollerViewport>
                  <MessageScrollerContent aria-label="Conversation" class="touch-manipulation mx-auto max-w-3xl gap-5 px-5 py-8 sm:px-8">
                    <template v-for="item in timeline" :key="item.id">
                      <MessageScrollerItem :message-id="`${item.id}-user`">
                        <Message align="end">
                          <MessageContent>
                            <Bubble align="end" variant="muted">
                              <BubbleContent class="whitespace-pre-wrap break-words">{{ item.prompt }}</BubbleContent>
                            </Bubble>
                          </MessageContent>
                        </Message>
                      </MessageScrollerItem>
                      <MessageScrollerItem :message-id="`${item.id}-assistant`">
                        <Message>
                          <MessageContent class="w-full gap-3">
                            <header class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                              <strong>{{ item.kind === "pipeline" && item.output ? t.result : t[item.kind] }}</strong>
                              <span v-if="item.id !== currentRun?.id" class="text-muted-foreground">{{ t[item.status] }}</span>
                            </header>
                            <ToolTrace :prefix="t.tools" v-if="item.tools.length" :tools="item.tools" :results="item.tool_results" />
                            <ReplyMarkdown v-if="item.output && item.kind === 'chat'" :text="item.output" />
                            <p v-else-if="item.output" class="workbench-result whitespace-pre-wrap break-words">{{ item.output }}</p>
                            <ToolTrace v-if="executedTasks(item).tools.length" :prefix="t.tools" v-bind="executedTasks(item)" />
                            <div v-if="item.model_label && (item.workflow_brief || item.kind === 'pipeline')"
                              class="model-progress" role="status" :data-active="!!item.model_activity">
                              <strong>{{ workflowProgress(item, t) }}</strong>
                              <p v-if="item.workflow_brief">{{ item.workflow_brief }}</p>
                            </div>
                            <p v-if="item.error" role="alert" class="text-destructive">{{ item.error }}</p>
                            <section v-if="item.status === 'waiting'" class="workbench-approval" aria-label="Approval requested"
                              @vue:mounted="(vnode: VNode) => vnode.el?.scrollIntoView({ block: 'nearest' })">
                              <h3 class="text-sm font-semibold">{{ item.workflow_execution ? t.reviewPlan : t.draft }}</h3>
                              <p class="whitespace-pre-wrap break-words">{{ workflowApprovalText(item) }}</p>
                              <div class="flex gap-2">
                                <Button size="sm" :disabled="state.busy || !!ui.reconnect" @click="workbench?.decide(true)">{{ t.approve }}</Button>
                                <Button size="sm" variant="outline" :disabled="state.busy" @click="workbench?.decide(false)">{{ t.reject }}</Button>
                              </div>
                            </section>
                            <div class="orbit-actions">
                              <template v-if="isTerminal(item.status)">
                                <Button v-for="v in [1, 0]" :key="v" variant="ghost" size="icon-sm" :disabled="!!ui.pending"
                                  :aria-pressed="ui.ratings[item.id]?.value === v" :aria-label="v ? t.good : t.bad"
                                  :title="v ? t.good : t.bad" @click="workbench?.rate(item.id, v)">
                                  <ThumbsUp v-if="v" /><ThumbsDown v-else />
                                </Button>
                              </template>
                              <Button variant="ghost" size="icon-sm" :title="t.inspect" :aria-label="t.inspect" @click="observe(item)"><Activity /></Button>
                              <Button v-if="ui.ratings[item.id]?.sync === 'retry'" variant="ghost" size="sm"
                                @click="workbench?.rate(item.id, ui.ratings[item.id].value)">{{ t.retry }}</Button>
                              <small v-else-if="ui.ratings[item.id]">{{ ui.ratings[item.id].sync === "sent" ? t.sent : t.saved }}</small>
                            </div>
                          </MessageContent>
                        </Message>
                      </MessageScrollerItem>
                    </template>
                  </MessageScrollerContent>
                </MessageScrollerViewport>
                <MessageScrollerButton />
              </MessageScroller>
            </div>
            <footer class="mx-auto w-full max-w-3xl px-5 pb-4 sm:px-8 sm:pb-6">
              <p v-if="reconnecting(ui)" role="status" class="mb-2 text-sm text-muted-foreground">{{ t.pending }}</p>
              <p v-else-if="state.error || ui.error || ui.reconnect || authLocked(ui)" role="alert" class="mb-2 text-sm text-destructive">{{ state.error || ui.error || reconnectNotice(ui, t) }}</p>
              <p v-if="!state.connected && active" role="status" class="mb-2 text-sm text-muted-foreground">{{ t.reconnect }}</p>
              <form ref="composer" @submit.prevent="send">
                <InputGroup class="workbench-composer rounded-2xl bg-card">
                  <InputGroupTextarea v-model="prompt" :aria-label="t.message" :maxlength="8000" :rows="2" :disabled="!ready"
                    :placeholder="kind === 'chat' ? t.chatPrompt : t.pipelinePrompt" @keydown="onComposerKey" />
                  <InputGroupAddon align="block-end" class="justify-between">
                    <ModelPicker :ui="ui" :api="workbench" :t="t" :kind="kind" :disabled="!ready || active || state.busy"
                      @settings="settings = true" />
                    <InputGroupButton v-if="active" type="button" variant="outline" :disabled="state.busy" @click="workbench?.cancel()">
                      {{ t.cancel }}
                    </InputGroupButton>
                    <InputGroupButton type="submit" variant="default" size="icon-sm" :aria-label="t.send" :disabled="!canSend">
                      <ArrowUpIcon />
                    </InputGroupButton>
                  </InputGroupAddon>
                </InputGroup>
              </form>
              <div v-if="ready && !timeline.length" class="workbench-suggestions">
                <template v-if="kind === 'chat'">
                  <Button v-for="(suggestion, index) in chatSuggestions" :key="suggestion.label"
                    variant="outline" size="sm" @click="useExample(suggestion.prompt)">
                    <component :is="suggestionIcons[index]" />{{ t.suggestions[index] }}<small>{{ exampleHint(inference(ui, kind), t) }}</small>
                  </Button>
                </template>
                <Button v-else variant="outline" size="sm" @click="useExample(mode.sample)"><GitBranchIcon />{{ t.cleanup }}<small>{{ exampleHint(inference(ui, kind), t) }}</small></Button>
              </div>
            </footer>
          </MessageScrollerProvider>
        </div>
        <aside v-if="kind === 'pipeline'" aria-label="Workflow progress" class="workbench-steps">
          <h2>{{ t.workflowSteps }}</h2>
          <WorkflowDag :graph="liveWorkflow(currentRun)" />
        </aside>
      </div>
    </section>
  </main>
</template>
