<script setup lang="ts">
import { workbenchCopy } from "@/components/agent/copy";
import { computed, provide, onMounted, onUnmounted, ref, shallowRef, watch, type VNode } from "vue";
import { type Run, executedTasks, isTerminal, promptParts, latestTaskRun, workflowProgress, workflowApprovalText, type Kind, type WorkbenchState } from "@workbench/api-client";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { PanelLeft, Keyboard, Activity, Settings, ThumbsUp, ThumbsDown, ListChecks, WholeWord, FileTextIcon, GitBranchIcon, GitFork, HomeIcon, LayoutGridIcon, PlusIcon, SearchIcon, SparklesIcon } from "@lucide/vue";
import { focusRail, watchRail, chatSuggestions, pushWorkbenchView, workbenchRoute, type WorkbenchView } from "@workbench/design-tokens/workspace";
import { chatWorkflow, liveWorkflow } from "@workbench/design-tokens/workflow";
import { authLocked, reconnectNotice, reconnecting, inference, createPersonal, defaults, runMetaDetails, runModelMeta, runProviderMark, type Personal } from "@workbench/api-client/personal";
import { copy, exampleHint } from "@workbench/design-tokens/locale";
import PromptInput from "@/components/agent/PromptInput.vue";
import ModelSettings from "@/components/agent/ModelSettings.vue";
import Observability from "@/components/agent/Observability.vue";
import Gallery from "@/components/agent/Gallery.vue";
import HomeDashboard from "@/components/agent/HomeDashboard.vue";
import SessionRow from "@/components/agent/SessionRow.vue";
import SignIn from "@/components/agent/SignIn.vue";
import TodoArtifact from "@/components/agent/TodoArtifact.vue";
import ToolTrace from "@/components/agent/ToolTrace.vue";
import ReplyMarkdown from "@/components/agent/ReplyMarkdown.vue";
import ReasoningBlock from "@/components/agent/ReasoningBlock.vue";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { Button } from "@/components/ui/button";
import { Message, MessageContent } from "@/components/ui/message";
import {
  MessageScroller, MessageScrollerButton, MessageScrollerContent, MessageScrollerItem,
  MessageScrollerProvider, MessageScrollerViewport,
} from "@/components/ui/message-scroller";

const rail = ref(!matchMedia("(max-width: 760px)").matches);
const suggestionIcons = [SparklesIcon, GitBranchIcon, ListChecks, WholeWord];

const viewIcons = {
  home: HomeIcon, sessions: SparklesIcon, observe: Activity, gallery: LayoutGridIcon, settings: Settings,
} as const;

const initialRoute = workbenchRoute(new URL(location.href));
const state = ref<WorkbenchState>({ history: [], busy: false, connected: true, error: "" });
let workbench: Personal | undefined;
const ui = shallowRef(defaults);
const view = ref<WorkbenchView>(initialRoute.view);
const inspectId = ref(initialRoute.traceId ?? "");
const pendingSessionId = ref(initialRoute.sessionId ?? "");
const t = computed(() => copy(ui.value.locale, isTauri() ? "tauri" : "vue"));
provide(workbenchCopy, t);
watch(() => ui.value.locale, locale => { document.documentElement.lang = locale; }, { immediate: true });
// Every sidebar view renders in the main column, so the sidebar stays in place.
function show(target: WorkbenchView, options?: { sessionId?: string; traceId?: string; replace?: boolean }) {
  if (rail.value && matchMedia("(max-width: 760px)").matches) toggleRail();
  view.value = target;
  pushWorkbenchView(target, isTauri(), options);
}
function observe(run?: Pick<Run, "id">) {
  inspectId.value = run?.id ?? "";
  show("observe", { traceId: run?.id });
}
function syncView() {
  const next = workbenchRoute(new URL(location.href));
  view.value = next.view;
  if (next.view === "observe") inspectId.value = next.traceId ?? "";
  if (next.view === "sessions" && next.sessionId && next.sessionId !== currentRun.value?.thread_id) {
    if (workbench) void workbench.open(next.sessionId);
    else pendingSessionId.value = next.sessionId;
  }
}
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
        if (pendingSessionId.value) {
          const id = pendingSessionId.value;
          pendingSessionId.value = "";
          void workbench.open(id);
        }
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
const sessionQuery = ref("");
const filteredSessions = computed(() => {
  const needle = sessionQuery.value.trim().toLowerCase();
  if (!needle) return ui.value.sessions;
  return ui.value.sessions.filter(s => s.title.toLowerCase().includes(needle));
});

const composer = ref<HTMLElement>();
const active = computed(() => !!state.value.run && !isTerminal(state.value.run.status));
const timeline = computed(() => {
  const { history, run } = state.value;
  return run ? [...history, run] : history;
});
const taskRun = computed(() => latestTaskRun(timeline.value));
const currentRun = computed(() => state.value.run);

let unwatch: (() => void) | undefined;
function toggleRail() {
  rail.value = !rail.value;
  focusRail(rail.value);
}
onMounted(() => {
  unwatch = watchRail(open => { rail.value = open; });
  void connect();
  window.addEventListener("popstate", syncView);
});
onUnmounted(() => {
  unwatch?.();
  window.removeEventListener("popstate", syncView);
  workbench?.close();
});

watch(() => state.value.run?.id, () => {
  const run = state.value.run;
  if (!run) return;
  kind.value = run.kind;
});
watch(view, value => { document.title = value === "gallery" ? "Gallery | jyje/agent" : "jyje/agent"; }, { immediate: true });

async function send(message: string) {
  const started = await workbench?.start(kind.value, message);
  if (started) prompt.value = "";
  return started;
}

watch(() => currentRun.value?.thread_id, id => {
  if (id && view.value === "sessions") {
    pushWorkbenchView("sessions", isTauri(), { sessionId: id, replace: true });
  }
});

function newSession() {
  workbench?.reset();
  prompt.value = "";
  if (ui.value.model.provider === "none") workbench?.choose(defaults.model);
  kind.value = "chat";
  show("sessions");
}

function openSession(id: string) {
  prompt.value = "";
  show("sessions", { sessionId: id });
  void workbench?.open(id);
}

function useExample(text: string) {
  prompt.value = text;
  composer.value?.querySelector("textarea")?.focus();
}

</script>

<template>
  <SignIn v-if="authLocked(ui)" :ui="ui" :api="workbench" :t="t" />
  <main v-else class="workbench" :data-rail="rail">
    <a href="#workspace-content" class="workspace-skip">{{ t.skip }}</a>
    <aside @keydown.esc="!$event.defaultPrevented && toggleRail()" id="navigation" :inert="!rail" class="workbench-rail flex flex-col gap-3 px-4 py-3 min-[761px]:gap-5 min-[761px]:px-5 min-[761px]:py-6">
      <h1 class="workbench-brand">
        <button type="button" class="workbench-brand-link" :aria-current="view === 'home' ? 'page' : undefined"
          @click="show('home')">
          <span class="workbench-logo" aria-hidden="true" /> jyje/agent
        </button>
      </h1>
      <nav class="workbench-nav" :aria-label="t.views">
        <div class="agent-sessions-row">
          <Button variant="ghost" class="workbench-mode" :aria-current="view === 'sessions' ? 'page' : undefined"
            @click="show('sessions')">
            <SparklesIcon /> {{ t.sessions }}
          </Button>
          <Button variant="ghost" size="icon" class="agent-session-add"
            :aria-label="t.newSession" :title="t.newSession" :disabled="!ready || state.busy || active" @click="newSession">
            <PlusIcon />
          </Button>
        </div>
        <div v-if="ui.sessions.length" class="agent-tree" role="group" :aria-label="t.recent">
          <label v-if="ui.sessions.length >= 3" class="agent-session-search">
            <SearchIcon aria-hidden="true" />
            <input v-model="sessionQuery" type="search" :placeholder="t.searchSessions" :aria-label="t.searchSessions" />
          </label>
          <div class="agent-history">
            <SessionRow v-for="session in filteredSessions" :key="session.id" :session="session"
              :active="view === 'sessions' && session.id === currentRun?.thread_id"
              :disabled="state.busy || active" :t="t"
              @open="openSession"
              @rename="(id, title) => workbench?.renameSession(id, title)"
              @pin="(id, pinned) => workbench?.pinSession(id, pinned)"
              @fork="id => workbench?.forkSession(id)"
              @inspect="s => observe(s.runs.length ? { id: s.runs[s.runs.length - 1] } : undefined)"
              @delete="id => workbench?.deleteSession(id)" />
          </div>
        </div>
        <Button v-for="target in (['observe', 'gallery'] as const)" :key="target" variant="ghost" class="workbench-mode"
          :aria-current="view === target ? 'page' : undefined"
          @click="target === 'observe' ? observe() : show(target)">
          <component :is="viewIcons[target]" /> {{ t[target] }}
        </Button>
      </nav>
      <div class="agent-bottom">
        <Button variant="ghost" class="workbench-mode" :aria-current="view === 'settings' ? 'page' : undefined"
          @click="show('settings')"><Settings />{{ t.settings }}</Button>
      </div>
    </aside>

    <section id="workspace-content" tabindex="-1" class="workbench-column">
      <header class="workbench-top">
        <Button variant="ghost" size="icon" :aria-label="t.toggle" :aria-expanded="rail"
          aria-controls="navigation" @click="toggleRail"><PanelLeft /></Button>
        <div class="workbench-current"><component :is="viewIcons[view]" aria-hidden="true" /> {{ t[view] }}</div>
        <span v-if="currentRun && view === 'sessions'" class="workbench-status" :data-status="currentRun.status" role="status">{{ t[currentRun.status] }}</span>
        <Button variant="ghost" size="icon" :aria-label="t.shortcuts" popovertarget="shortcuts"><Keyboard /></Button>
        <div id="shortcuts" popover="auto" class="workbench-keys">
          <strong>{{ t.shortcuts }}</strong>
          <p>{{ t.sendKey }} <kbd>Enter</kbd></p>
          <p>{{ t.newline }} <kbd>Shift + Enter</kbd></p>
        </div>
      </header>
      <div v-if="view === 'home'" class="workbench-page">
        <HomeDashboard :ui="ui" :t="t" :ready="ready" @navigate="show" @new-session="newSession" @open-session="openSession" />
      </div>
      <div v-else-if="view === 'settings'" class="workbench-page">
        <div v-if="!ready" role="status" class="mx-auto flex w-full max-w-[46rem] flex-wrap items-center gap-3 px-6 pt-4 text-sm">
          <p :class="{ 'text-destructive': startupError }">{{ startupError || t.startup }}</p>
          <Button v-if="startupError" variant="outline" size="sm" :disabled="starting" @click="connect">{{ t.retryConnection }}</Button>
        </div>
        <ModelSettings :ui="ui" :api="workbench" :t="t" :disabled="!ready || state.busy || active" />
      </div>
      <div v-else-if="view === 'observe'" class="workbench-page">
        <Observability :ui="ui" :api="workbench" :t="t" :focus="inspectId" @open="openSession" />
      </div>
      <div v-else-if="view === 'gallery'" class="workbench-page">
        <Gallery />
      </div>
      <div v-else class="workbench-body" :data-mode="kind">
        <div class="workbench-flow" :data-empty="ready && !timeline.length">
          <MessageScrollerProvider auto-scroll>
            <div class="min-h-0 flex-1">
              <div v-if="!ready" class="grid h-full place-content-center gap-3 px-6 text-center" role="status">
                <p>{{ startupError || t.startup }}</p>
                <Button v-if="startupError" variant="outline" :disabled="starting" @click="connect">{{ t.retryConnection }}</Button>
              </div>
              <div v-else-if="!timeline.length" class="workbench-empty">
                <div class="workbench-welcome">
                  <span class="workbench-emblem" aria-hidden="true">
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
                              <BubbleContent class="whitespace-pre-wrap break-words">{{ promptParts(item.prompt).text }}<span v-if="promptParts(item.prompt).files.length" class="bubble-files">
                                  <span v-for="(name, index) in promptParts(item.prompt).files" :key="`${name}-${index}`" class="prompt-attachment">
                                    <FileTextIcon aria-hidden="true" /><span>{{ name }}</span>
                                  </span>
                                </span></BubbleContent>
                            </Bubble>
                          </MessageContent>
                        </Message>
                      </MessageScrollerItem>
                      <MessageScrollerItem :message-id="`${item.id}-assistant`">
                        <Message>
                          <MessageContent class="w-full gap-3">
                            <ReasoningBlock v-if="item.reasoning || item.reasoning_active" :reasoning="item.reasoning"
                              :streaming="!!item.reasoning_active && item.status === 'running'"
                              :duration-ms="item.reasoning_duration_ms" :t="t" />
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
                            <div v-if="isTerminal(item.status)" class="agent-actions agent-action-enter">
                              <Button v-for="v in [1, 0]" :key="v" variant="ghost" size="icon-sm" :disabled="!!ui.pending"
                                :aria-pressed="ui.ratings[item.id]?.value === v" :aria-label="v ? t.good : t.bad"
                                :title="v ? t.good : t.bad" @click="workbench?.rate(item.id, v)">
                                <ThumbsUp v-if="v" /><ThumbsDown v-else />
                              </Button>
                              <Button variant="ghost" size="icon-sm" :title="t.inspect" :aria-label="t.inspect" @click="observe(item)"><Activity /></Button>
                              <Button v-if="ui.server?.persistent" variant="ghost" size="icon-sm"
                                :title="t.forkFromHere" :aria-label="t.forkFromHere" :disabled="state.busy || active"
                                @click="workbench?.forkSession(item.thread_id, item.id)"><GitFork /></Button>
                              <button v-if="runModelMeta(item, ui.savedProviders)" type="button" class="agent-meta-trigger"
                                @click="observe(item)">
                                <i v-if="runProviderMark(item, ui.savedProviders)" class="provider-mark"
                                  :data-provider="runProviderMark(item, ui.savedProviders)" aria-hidden="true" />
                                <span>{{ runModelMeta(item, ui.savedProviders) }}</span>
                                <dl class="agent-meta-tip" role="tooltip">
                                  <template v-if="runMetaDetails(item, ui.savedProviders).provider">
                                    <dt>{{ t.providers }}</dt><dd>{{ runMetaDetails(item, ui.savedProviders).provider }}</dd>
                                  </template>
                                  <template v-if="runMetaDetails(item, ui.savedProviders).model">
                                    <dt>{{ t.model }}</dt><dd>{{ runMetaDetails(item, ui.savedProviders).model }}<template v-if="runMetaDetails(item, ui.savedProviders).effort"> ({{ runMetaDetails(item, ui.savedProviders).effort }})</template></dd>
                                  </template>
                                  <template v-if="runMetaDetails(item, ui.savedProviders).latency">
                                    <dt>{{ t.latency }}</dt><dd>{{ runMetaDetails(item, ui.savedProviders).latency }}</dd>
                                  </template>
                                  <template v-if="runMetaDetails(item, ui.savedProviders).ttft">
                                    <dt>{{ t.ttft }}</dt><dd>{{ runMetaDetails(item, ui.savedProviders).ttft }}</dd>
                                  </template>
                                  <template v-if="runMetaDetails(item, ui.savedProviders).tps">
                                    <dt>{{ t.speed }}</dt><dd>{{ runMetaDetails(item, ui.savedProviders).tps }}</dd>
                                  </template>
                                  <template v-if="runMetaDetails(item, ui.savedProviders).tokens">
                                    <dt>{{ t.totalTokens }}</dt><dd>{{ runMetaDetails(item, ui.savedProviders).tokens }}</dd>
                                  </template>
                                  <template v-if="runMetaDetails(item, ui.savedProviders).calls">
                                    <dt>{{ t.calls }}</dt><dd>{{ runMetaDetails(item, ui.savedProviders).calls }}</dd>
                                  </template>
                                  <template v-if="runMetaDetails(item, ui.savedProviders).checkpoint">
                                    <dt>{{ t.checkpoint }}</dt><dd>{{ runMetaDetails(item, ui.savedProviders).checkpoint }}</dd>
                                  </template>
                                </dl>
                              </button>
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
              <TodoArtifact :key="kind" :graph="kind === 'chat' ? chatWorkflow(taskRun) : liveWorkflow(currentRun)"
                :title="kind === 'chat' ? t.todos : t.workflowSteps" :run="kind === 'chat' ? taskRun : currentRun" />
              <div ref="composer">
                <PromptInput v-model="prompt" :ui="ui" :api="workbench" :t="t" :kind="kind" :ready="ready"
                  :busy="state.busy" :active="active" :submit="send" @settings="show('settings')" />
              </div>
              <div v-if="ready && !timeline.length" class="workbench-suggestions">
                <Button v-for="(suggestion, index) in chatSuggestions" :key="suggestion.label"
                  variant="outline" size="sm" @click="useExample(suggestion.prompt)">
                  <component :is="suggestionIcons[index]" />{{ t.suggestions[index] }}<small>{{ exampleHint(inference(ui, 'chat'), t) }}</small>
                </Button>
              </div>
            </footer>
          </MessageScrollerProvider>
        </div>
      </div>
    </section>
  </main>
</template>
