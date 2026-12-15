<script setup lang="ts">
import { computed, watch } from "vue";
import { ThumbsDown, ThumbsUp } from "@lucide/vue";
import type { Run } from "@workbench/api-client";
import { authLocked, spanTree, traceUsage, workspaceSummary, type Personal, type PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const props = defineProps<{ ui: PersonalState; api?: Personal; t: Copy; disabled: boolean; run?: Run; timeline: Run[] }>();
const emit = defineEmits<{ inspect: [run: Run]; opened: [] }>();
watch([() => props.run?.id, () => props.run?.status], ([id, status], _, onCleanup) => {
  if (id && status && props.api) onCleanup(props.api.followTrace(id, status));
}, { immediate: true });
const observation = computed(() => props.run && props.ui.observations[props.run.id]);
const tree = computed(() => spanTree(observation.value));
const usage = computed(() => traceUsage(observation.value));
const summary = computed(() => workspaceSummary(props.ui));
async function openRun(event: Event) {
  const id = String(new FormData(event.currentTarget as HTMLFormElement).get("run")).trim();
  if (await props.api?.open(id)) emit("opened");
}
</script>

<template>
  <div class="orbit-observe">
    <p class="text-sm text-muted-foreground">{{ t.scoreHint }}</p>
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
    <p v-if="ui.error" role="alert">{{ ui.error }}</p>
  </div>
</template>
