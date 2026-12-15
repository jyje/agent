<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Check, Copy as CopyIcon, ThumbsDown, ThumbsUp } from "@lucide/vue";
import { canEnterKey, type Run } from "@workbench/api-client";
import { authLocked, spanTree, traceUsage, workspaceSummary, copyDeviceCode, external, names, type Personal, type PersonalState, type External } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";

const props = defineProps<{ ui: PersonalState; api?: Personal; t: Copy; disabled: boolean; panel: string; run?: Run; timeline: Run[] }>();
const emit = defineEmits<{ close: []; inspect: [run: Run] }>();
watch([() => props.panel, () => props.run?.id, () => props.run?.status], ([panel, id, status], _, onCleanup) => {
  if (panel === "observe" && id && status && props.api) onCleanup(props.api.followTrace(id, status));
}, { immediate: true });
const observation = computed(() => props.run && props.ui.observations[props.run.id]);
const tree = computed(() => spanTree(observation.value));
const usage = computed(() => traceUsage(observation.value));
const summary = computed(() => workspaceSummary(props.ui));
const copied = ref<Partial<Record<External, boolean>>>({});
function copy(p: External) {
  const code = props.ui.connections[p]?.code;
  if (code) void copyDeviceCode(code, result => { copied.value[p] = result; });
}
const count = (p: External) => props.ui.models.filter(m => m.provider === p).length;
function signIn(event: Event) {
  const form = event.currentTarget as HTMLFormElement;
  void props.api?.signIn(String(new FormData(form).get("token") || ""));
  form.reset();
}
function connect(event: Event, provider: External) {
  const form = event.currentTarget as HTMLFormElement;
  void props.api?.connect(provider, String(new FormData(form).get("secret") || ""));
  form.reset();
}
async function openRun(event: Event) {
  const id = String(new FormData(event.currentTarget as HTMLFormElement).get("run")).trim();
  if (await props.api?.open(id)) emit("close");
}
</script>

<template>
  <Sheet :open="!!panel" @update:open="v => { if (!v) emit('close') }">
    <SheetContent class="orbit-sheet">
      <SheetHeader>
        <SheetTitle>{{ panel === "observe" ? t.observe : t.settings }}</SheetTitle>
        <SheetDescription>{{ panel === "observe" ? t.scoreHint : t.settingsHint }}</SheetDescription>
      </SheetHeader>
      <template v-if="panel === 'settings'">
        <label class="orbit-language">{{ t.language }}
          <select :value="ui.locale" @change="api?.setLocale(($event.target as HTMLSelectElement).value === 'ko' ? 'ko' : 'en')">
            <option value="en">English</option><option value="ko">한국어</option>
          </select>
        </label>
        <div v-if="ui.auth?.required" class="orbit-provider">
          <div class="orbit-language">
            <strong>{{ t.access }}</strong>
            <Button v-if="ui.auth.authenticated" type="button" variant="outline" size="sm" :disabled="disabled" @click="api?.signOut()">{{ t.signOut }}</Button>
          </div>
          <p v-if="ui.auth.authenticated">{{ t.signedInAs }}{{ ui.auth.user ? " · " + ui.auth.user : "" }}</p>
          <form v-else @submit.prevent="signIn">
            <Input type="password" name="token" autocomplete="off" :placeholder="t.accessToken" required />
            <Button size="sm" :disabled="ui.auth.busy">{{ ui.auth.busy ? t.pending : t.signIn }}</Button>
          </form>
          <p v-if="ui.auth.error" role="alert">{{ ui.auth.error }}</p>
        </div>
        <div v-if="api?.privateOrigin && !ui.server?.managed" class="orbit-provider">
          <label>{{ t.trustAddress }}
            <input type="checkbox" :checked="!!ui.trustPrivateHttp" :disabled="disabled && !ui.reconnect"
              @change="api.setPrivateAccess(($event.target as HTMLInputElement).checked)" />
          </label>
          <code>{{ api.privateOrigin }}</code><p>{{ t.vpnHint }}</p>
        </div>
        <h3>{{ t.providers }}</h3>
        <p v-if="ui.server?.managed">{{ t.managed }}</p>
        <div v-for="p in ui.server?.managed ? [] : external" :key="p" class="orbit-provider">
          <label><i class="provider-mark" :data-provider="p" aria-hidden="true" />{{ names[p] }}
            <small v-if="count(p)">{{ count(p) }} {{ t.models }}</small>
            <input type="checkbox" :checked="!!ui.connections[p]?.enabled" :disabled="authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === p)"
              @change="api?.toggle(p, ($event.target as HTMLInputElement).checked)" />
          </label>
          <template v-if="ui.connections[p]?.enabled">
            <p v-if="!canEnterKey(ui.trustPrivateHttp)">{{ api?.privateOrigin ? t.trustFirst : t.secure }}</p>
            <template v-else-if="!count(p)">
              <p v-if="ui.connections[p]?.code">
                <a :href="ui.connections[p]?.url" target="_blank" rel="noreferrer">{{ ui.connections[p]?.url }}</a>
                <Button type="button" variant="outline" class="device-code" :aria-label="copied[p] ? t.copied : t.copyCode" @click="copy(p)">
                  <code>{{ ui.connections[p]?.code }}</code><Check v-if="copied[p]" /><CopyIcon v-else />
                </Button>
                <small role="status">{{ copied[p] ? t.copied : copied[p] === false ? t.copyFailed : "" }}</small>
              </p>
              <form v-else @submit.prevent="connect($event,p)">
                <Input v-if="p === 'openai' || p === 'nim'" type="password" name="secret" autocomplete="off" :placeholder="t.temporary" required />
                <Button size="sm" :disabled="ui.connections[p]?.busy">
                  {{ ui.connections[p]?.busy ? t.pending : p === "codex" || p === "copilot" ? t.login : t.connect }}
                </Button>
              </form>
              <p v-if="ui.connections[p]?.error" role="alert">{{ ui.connections[p]?.error }}</p>
            </template>
          </template>
        </div>
        <p>{{ t.safety }}</p><p v-if="api?.localDevices">{{ t.deviceStore }}</p>
      </template>
      <template v-else>
        <div class="orbit-stats">
          <div class="score-overview">
            <ThumbsUp />{{ summary.helpful }}<ThumbsDown />{{ summary.unhelpful }}
            <small v-if="summary.approvalRate !== undefined">{{ t.approvalRate }} {{ summary.approvalRate }}%</small>
          </div>
          <p v-if="summary.calls > 0 || summary.runs > 0" class="orbit-usage">
            {{ t.calls }} · {{ summary.calls }}{{ summary.total_tokens > 0 ? ` · ${t.totalTokens} ${summary.total_tokens.toLocaleString()} (${t.input} ${summary.input_tokens.toLocaleString()} / ${t.output} ${summary.output_tokens.toLocaleString()})` : "" }}
          </p>
        </div>
        <form @submit.prevent="openRun">
          <Input name="run" :placeholder="t.runId" pattern="[a-fA-F0-9-]{36}" required /><Button :disabled="disabled || authLocked(ui)">{{ t.open }}</Button>
        </form>
        <div v-if="run" class="trace-panel">
          <h3>{{ t.session }}</h3><code>{{ run.thread_id }}</code>
          <nav :aria-label="t.trace">
            <Button v-for="(item, i) in timeline.filter(item => item.thread_id === run?.thread_id)" :key="item.id"
              size="sm" :variant="item.id === run.id ? 'default' : 'outline'" :title="item.prompt"
              @click="emit('inspect', item)">{{ t.trace }} {{ i + 1 }}</Button>
          </nav>
          <details><summary>{{ t.detail }}</summary><strong>{{ t.trace }}</strong><code>{{ run.trace_id }}</code>
            <strong>{{ t.run }}</strong><code>{{ run.id }}</code></details>
          <details class="trace-result"><summary>{{ t.result }} · {{ t[run.status] }}</summary>
            <strong>{{ t.input }}</strong><p>{{ run.prompt }}</p><strong>{{ t.output }}</strong>
            <p>{{ run.workflow_brief || run.output || run.error || t[run.status] }}</p>
          </details>
          <div class="orbit-language"><h3>{{ t.spans }} · {{ tree.length }}</h3>
            <Button size="sm" variant="ghost" @click="api?.inspect(run)">{{ t.refresh }}</Button></div>
          <p role="status">
            {{ t.calls }} · {{ usage.calls }}{{ usage.total_tokens > 0 ? ` · ${t.totalTokens} ${usage.total_tokens.toLocaleString()} (${t.input} ${usage.input_tokens.toLocaleString()} / ${t.output} ${usage.output_tokens.toLocaleString()})` : "" }}{{ run.status === "running" ? " · " + t.autoRefresh : "" }}
          </p>
          <p v-if="ui.traceError" role="alert">{{ ui.traceError }}</p>
          <details v-for="s in tree" :key="s.id" class="orbit-span" :style="{marginInlineStart: s.depth * 12 + 'px'}"
            :data-failed="s.failed" :data-inference="!!s.inference">
            <summary><strong>{{ s.inference ? t.inference : s.name }}</strong><span>{{ s.duration_ms }} ms</span>
              <small v-if="s.inference">{{ s.inference.provider }} · {{ s.inference.model }}</small>
            </summary>
            <p v-if="s.inference">
              <template v-if="s.inference.input_tokens != null">{{ t.input }} {{ s.inference.input_tokens }} · {{ t.output }} {{ s.inference.output_tokens }} tok<br /></template>
              {{ s.inference.tools.join(", ") || (s.inference.characters ?? 0) + " " + t.characters }}
            </p>
            <code>{{ s.id }}</code>
          </details>
        </div>
        <p v-else>{{ t.noTrace }}</p>
      </template>
      <p v-if="ui.error" role="alert">{{ ui.error }}</p>
    </SheetContent>
  </Sheet>
</template>
