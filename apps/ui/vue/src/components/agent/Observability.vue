<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ExternalLinkIcon, RefreshCwIcon, XIcon } from "@lucide/vue";
import { errorMessage, type Run } from "@workbench/api-client";
import {
  emptyOverview, filterRows, formatLatency, formatTime, formatTokens, observeTabs, overviewTotals, related, shortId,
  type ObserveSelection, type ObserveTab, type Overview, type SpanRow,
} from "@workbench/api-client/observability";
import type { Personal, PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// Langfuse-style data grid: every session, trace and span, with a detail panel for the selected row.
const props = defineProps<{
  ui: Pick<PersonalState, "sessions" | "ratings" | "locale">;
  api?: Pick<Personal, "overview" | "runDetail">;
  t: Copy;
  focus?: string;
  // The sessions belong to another workspace, so the grid cannot open them.
  detached?: boolean;
}>();
const emit = defineEmits<{ open: [session: string] }>();
const data = ref<Overview>(emptyOverview);
const loading = ref(false);
const error = ref("");
const tab = ref<ObserveTab>(props.focus ? "traces" : "sessions");
const query = ref("");
const selection = ref<ObserveSelection>(props.focus ? { tab: "traces", id: props.focus } : undefined);
const detail = ref<Run>();
let timer: ReturnType<typeof setTimeout> | undefined;
let sequence = 0;

async function load() {
  if (!props.api) return;
  const current = ++sequence;
  loading.value = true;
  try {
    const next = await props.api.overview();
    if (current !== sequence) return;
    data.value = next;
    error.value = "";
  } catch (err) {
    if (current === sequence) error.value = errorMessage(err);
  } finally {
    if (current === sequence) loading.value = false;
  }
  clearTimeout(timer);
  // Only a running trace changes on its own.
  if (current === sequence && data.value.traces.some(row => row.status === "running")) timer = setTimeout(load, 1500);
}
onMounted(load);
onBeforeUnmount(() => { sequence++; clearTimeout(timer); });
watch(() => [
  props.ui.sessions.map(s => `${s.id}:${s.status}:${s.runs.length}`).join(),
  Object.entries(props.ui.ratings).map(([id, r]) => `${id}:${r.value}:${r.sync}`).join(),
], load);
watch(() => props.focus, id => { if (id) pick("traces", id); });

const totals = computed(() => overviewTotals(data.value));
const rows = computed(() => ({
  sessions: filterRows(data.value.sessions, query.value),
  traces: filterRows(data.value.traces, query.value),
  spans: filterRows(data.value.spans, query.value),
}));
const picked = computed(() => related(data.value, selection.value));
const traceId = computed(() => picked.value?.tab === "traces" ? picked.value.trace.id : undefined);
watch(traceId, async id => {
  detail.value = undefined;
  if (!id || !props.api) return;
  try {
    const run = await props.api.runDetail(id);
    if (traceId.value === id) detail.value = run;
  } catch { /* The grid row still shows the stored metrics. */ }
}, { immediate: true });

// Rows toggle the panel; links inside the panel always move to their target.
function pick(next: ObserveTab, id: string, toggle = false) {
  const same = selection.value?.tab === next && selection.value.id === id;
  tab.value = next;
  selection.value = toggle && same ? undefined : { tab: next, id };
}
// Keep the selected row in view when the panel moves to it.
watch(selection, () => nextTick(() => document.querySelector(".obs-grid tr[aria-selected='true']")?.scrollIntoView({ block: "nearest" })));
const selected = (kind: ObserveTab, id: string) => selection.value?.tab === kind && selection.value.id === id;
const typeLabel = (type: SpanRow["type"]) => type === "generation" ? props.t.generation : type === "tool" ? props.t.tool : props.t.span;
function sessionFeedback(sessionId: string) {
  const rated = data.value.traces.filter(row => row.session === sessionId && row.rating != null);
  if (!rated.length) return "–";
  const good = rated.filter(row => row.rating === 1).length;
  const bad = rated.length - good;
  if (good && bad) return `${props.t.good} ${good} · ${props.t.bad} ${bad}`;
  return good ? `${props.t.good}${good > 1 ? ` (${good})` : ""}` : `${props.t.bad}${bad > 1 ? ` (${bad})` : ""}`;
}
const locale = computed(() => props.ui.locale);
</script>

<template>
  <div class="agent-observe" :data-detail="!!picked">
    <div class="obs-metrics" role="list" :aria-label="t.workspaceUsage">
      <div role="listitem"><span>{{ t.sessions }}</span><strong>{{ totals.sessions }}</strong></div>
      <div role="listitem"><span>{{ t.traces }}</span><strong>{{ totals.traces }}</strong></div>
      <div role="listitem"><span>{{ t.calls }}</span><strong>{{ totals.calls }}</strong></div>
      <div role="listitem"><span>{{ t.totalTokens }}</span><strong>{{ totals.tokens.toLocaleString() }}</strong></div>
      <div role="listitem"><span>{{ t.avgLatency }}</span><strong>{{ formatLatency(totals.avgLatency) }}</strong></div>
      <div role="listitem" :data-alert="totals.errors > 0"><span>{{ t.errors }}</span><strong>{{ totals.errors }}</strong></div>
      <div role="listitem"><span>{{ t.approvalRate }}</span><strong>{{ totals.positive == null ? "–" : totals.positive + "%" }}</strong></div>
    </div>

    <div class="obs-toolbar">
      <div class="obs-tabs" role="tablist">
        <button v-for="item in observeTabs" :key="item" type="button" role="tab" :aria-selected="tab === item" @click="tab = item">
          {{ t[item] }} <small>{{ rows[item].length }}</small>
        </button>
      </div>
      <Input v-model="query" type="search" :placeholder="t.filter" :aria-label="t.filter" />
      <Button size="icon-sm" variant="ghost" :aria-label="t.refresh" :title="t.refresh" :data-loading="loading" @click="load">
        <RefreshCwIcon />
      </Button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>

    <div class="obs-body">
      <div class="obs-grid" role="tabpanel" tabindex="0">
        <table v-if="tab === 'sessions'">
          <thead><tr>
            <th>{{ t.session }}</th><th>{{ t.started }}</th><th>{{ t.status }}</th><th class="num">{{ t.traces }}</th>
            <th class="num">{{ t.duration }}</th><th class="num">{{ t.calls }}</th><th class="num">{{ t.totalTokens }}</th><th>{{ t.model }}</th><th>{{ t.feedback }}</th>
          </tr></thead>
          <tbody>
            <tr v-for="row in rows.sessions" :key="row.id" tabindex="0" :aria-selected="selected('sessions', row.id)"
              @click="pick('sessions', row.id, true)" @keydown.enter="pick('sessions', row.id, true)">
              <td class="obs-name"><span>{{ row.title }}</span><code>{{ shortId(row.id) }}</code></td>
              <td>{{ formatTime(row.started_at, locale) }}</td>
              <td><span class="obs-status" :data-status="row.status">{{ t[row.status] }}</span></td>
              <td class="num">{{ row.traces }}</td><td class="num">{{ formatLatency(row.latency_ms) }}</td>
              <td class="num">{{ row.usage.calls }}</td>
              <td class="num">{{ formatTokens(row.usage.input_tokens, row.usage.output_tokens) }}</td>
              <td class="obs-muted">{{ row.models.join(", ") || "–" }}</td>
              <td>{{ sessionFeedback(row.id) }}</td>
            </tr>
          </tbody>
        </table>
        <table v-else-if="tab === 'traces'">
          <thead><tr>
            <th>{{ t.time }}</th><th>{{ t.name }}</th><th>{{ t.session }}</th><th>{{ t.status }}</th><th class="num">{{ t.latency }}</th>
            <th class="num">{{ t.spans }}</th><th class="num">{{ t.totalTokens }}</th><th>{{ t.model }}</th><th>{{ t.feedback }}</th>
          </tr></thead>
          <tbody>
            <tr v-for="row in rows.traces" :key="row.id" tabindex="0" :aria-selected="selected('traces', row.id)"
              @click="pick('traces', row.id, true)" @keydown.enter="pick('traces', row.id, true)">
              <td>{{ formatTime(row.started_at, locale) }}</td>
              <td class="obs-name"><span>{{ row.name }}</span><code>{{ shortId(row.id) }}</code></td>
              <td><code>{{ shortId(row.session) }}</code></td>
              <td><span class="obs-status" :data-status="row.status">{{ t[row.status] }}</span></td>
              <td class="num">{{ formatLatency(row.latency_ms) }}</td><td class="num">{{ row.spans }}</td>
              <td class="num">{{ formatTokens(row.usage.input_tokens, row.usage.output_tokens) }}</td>
              <td class="obs-muted">{{ row.model || "–" }}</td>
              <td>{{ row.rating == null ? "–" : row.rating ? t.good : t.bad }}</td>
            </tr>
          </tbody>
        </table>
        <table v-else>
          <thead><tr>
            <th>{{ t.time }}</th><th>{{ t.name }}</th><th>{{ t.type }}</th><th>{{ t.trace }}</th>
            <th class="num">{{ t.duration }}</th><th>{{ t.model }}</th><th class="num">{{ t.totalTokens }}</th>
          </tr></thead>
          <tbody>
            <tr v-for="row in rows.spans" :key="row.trace + row.id" tabindex="0" :aria-selected="selected('spans', row.id)"
              :data-failed="row.failed" @click="pick('spans', row.id, true)" @keydown.enter="pick('spans', row.id, true)">
              <td>{{ formatTime(row.started_at, locale) }}</td>
              <td class="obs-name"><span>{{ row.name }}</span></td>
              <td><span class="obs-type" :data-type="row.type">{{ typeLabel(row.type) }}</span></td>
              <td><code>{{ shortId(row.trace) }}</code></td>
              <td class="num">{{ formatLatency(row.duration_ms) }}</td>
              <td class="obs-muted">{{ row.model || "–" }}</td>
              <td class="num">{{ formatTokens(row.input_tokens, row.output_tokens) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-if="!rows[tab].length" class="obs-empty">{{ loading ? t.loading : t.noRows }}</p>
      </div>

      <aside v-if="picked" class="obs-detail" :aria-label="t.detail">
        <header>
          <small>{{ t[picked.tab] }}</small>
          <Button size="icon-sm" variant="ghost" :aria-label="t.close" @click="selection = undefined"><XIcon /></Button>
        </header>

        <template v-if="picked.tab === 'sessions'">
          <h3>{{ picked.session.title }}</h3><code>{{ picked.session.id }}</code>
          <dl>
            <div><dt>{{ t.status }}</dt><dd><span class="obs-status" :data-status="picked.session.status">{{ t[picked.session.status] }}</span></dd></div>
            <div><dt>{{ t.traces }}</dt><dd>{{ picked.session.traces }}</dd></div>
            <div><dt>{{ t.duration }}</dt><dd>{{ formatLatency(picked.session.latency_ms) }}</dd></div>
            <div><dt>{{ t.calls }}</dt><dd>{{ picked.session.usage.calls }}</dd></div>
            <div><dt>{{ t.input }}</dt><dd>{{ picked.session.usage.input_tokens.toLocaleString() }} tok</dd></div>
            <div><dt>{{ t.output }}</dt><dd>{{ picked.session.usage.output_tokens.toLocaleString() }} tok</dd></div>
            <div><dt>{{ t.errors }}</dt><dd>{{ picked.session.errors }}</dd></div>
            <div><dt>{{ t.started }}</dt><dd>{{ formatTime(picked.session.started_at, locale) }}</dd></div>
          </dl>
          <Button v-if="!detached" size="sm" variant="outline" @click="emit('open', picked.session.id)"><ExternalLinkIcon />{{ t.openSession }}</Button>
          <h4>{{ t.traces }}</h4>
          <ol class="obs-list">
            <li v-for="row in picked.traces" :key="row.id">
              <button type="button" @click="pick('traces', row.id)">
                <span>{{ row.name }}</span>
                <small>{{ formatLatency(row.latency_ms) }} · {{ formatTokens(row.usage.input_tokens, row.usage.output_tokens) }} tok</small>
              </button>
            </li>
          </ol>
        </template>

        <template v-else-if="picked.tab === 'traces'">
          <h3>{{ picked.trace.name }}</h3><code>{{ picked.trace.id }}</code>
          <dl>
            <div><dt>{{ t.status }}</dt><dd><span class="obs-status" :data-status="picked.trace.status">{{ t[picked.trace.status] }}</span></dd></div>
            <div><dt>{{ t.latency }}</dt><dd>{{ formatLatency(picked.trace.latency_ms) }}</dd></div>
            <div v-if="picked.trace.ttft_ms != null"><dt>{{ t.ttft }}</dt><dd>{{ formatLatency(picked.trace.ttft_ms) }}</dd></div>
            <div v-if="picked.trace.tps != null"><dt>{{ t.speed }}</dt><dd>{{ picked.trace.tps.toFixed(1) }} tok/s</dd></div>
            <div><dt>{{ t.model }}</dt><dd>{{ picked.trace.model || "–" }}<small v-if="picked.trace.provider"> · {{ picked.trace.provider }}</small></dd></div>
            <div><dt>{{ t.calls }}</dt><dd>{{ picked.trace.usage.calls }}</dd></div>
            <div><dt>{{ t.input }}</dt><dd>{{ picked.trace.usage.input_tokens.toLocaleString() }} tok</dd></div>
            <div><dt>{{ t.output }}</dt><dd>{{ picked.trace.usage.output_tokens.toLocaleString() }} tok</dd></div>
            <div><dt>{{ t.spans }}</dt><dd>{{ picked.trace.spans }}</dd></div>
            <div><dt>{{ t.session }}</dt><dd><button type="button" class="obs-link" @click="pick('sessions', picked.trace.session)">{{ shortId(picked.trace.session) }}</button></dd></div>
          </dl>
          <section class="obs-io">
            <h4>{{ t.input }}</h4><pre>{{ detail?.prompt ?? picked.trace.name }}</pre>
            <h4>{{ t.output }}</h4><pre>{{ detail ? (detail.workflow_brief || detail.output || detail.error || t[detail.status]) : t.loading }}</pre>
          </section>
          <h4>{{ t.timeline }}</h4>
          <ol class="obs-waterfall">
            <li v-for="s in picked.spans" :key="s.id" :data-type="s.type" :data-failed="s.failed">
              <button type="button" :style="{ paddingInlineStart: `${s.depth * 0.75 + 0.4}rem` }" @click="pick('spans', s.id)">
                <span>{{ s.name }}</span><small>{{ formatLatency(s.duration_ms) }}</small>
              </button>
              <div><i :style="{ marginInlineStart: `${s.offset}%`, width: `${s.width}%` }" /></div>
            </li>
          </ol>
        </template>

        <template v-else>
          <h3>{{ picked.span.name }}</h3><code>{{ picked.span.id }}</code>
          <dl>
            <div><dt>{{ t.type }}</dt><dd><span class="obs-type" :data-type="picked.span.type">{{ typeLabel(picked.span.type) }}</span></dd></div>
            <div><dt>{{ t.duration }}</dt><dd>{{ formatLatency(picked.span.duration_ms) }}</dd></div>
            <div><dt>{{ t.started }}</dt><dd>{{ formatTime(picked.span.started_at, locale) }}</dd></div>
            <div><dt>{{ t.status }}</dt><dd>{{ picked.span.failed ? t.failed : t.completed }}</dd></div>
            <div v-if="picked.span.model"><dt>{{ t.model }}</dt><dd>{{ picked.span.model }}</dd></div>
            <div v-if="picked.span.input_tokens != null"><dt>{{ t.input }}</dt><dd>{{ picked.span.input_tokens }} tok</dd></div>
            <div v-if="picked.span.output_tokens != null"><dt>{{ t.output }}</dt><dd>{{ picked.span.output_tokens }} tok</dd></div>
            <div><dt>{{ t.parent }}</dt><dd><code>{{ picked.span.parent || "–" }}</code></dd></div>
          </dl>
          <Button v-if="picked.trace" size="sm" variant="outline" @click="pick('traces', picked.trace.id)"><span class="truncate">{{ t.trace }} · {{ picked.trace.name }}</span></Button>
        </template>
      </aside>
    </div>
  </div>
</template>
