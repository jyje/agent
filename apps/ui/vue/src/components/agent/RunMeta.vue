<script setup lang="ts">
import { computed } from "vue";
import type { Run } from "@workbench/api-client";
import { runMetaDetails, runModelMeta, runProviderMark, type SavedProvider } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card";

const props = defineProps<{ run: Run; savedProviders: readonly SavedProvider[]; t: Copy }>();
defineEmits<{ inspect: [] }>();

const meta = computed(() => runModelMeta(props.run, props.savedProviders));
const mark = computed(() => runProviderMark(props.run, props.savedProviders));
const details = computed(() => runMetaDetails(props.run, props.savedProviders));
</script>

<template>
  <HoverCard v-if="meta" :open-delay="150" :close-delay="100">
    <HoverCardTrigger as-child>
      <button type="button" class="agent-meta-trigger" @click="$emit('inspect')">
        <i v-if="mark" class="provider-mark" :data-provider="mark" aria-hidden="true" />
        <span>{{ meta }}</span>
      </button>
    </HoverCardTrigger>
    <HoverCardContent align="start" side="top" :collision-padding="12" class="agent-meta-card">
      <dl>
        <template v-if="details.provider"><dt>{{ t.providers }}</dt><dd>{{ details.provider }}</dd></template>
        <template v-if="details.model"><dt>{{ t.model }}</dt><dd>{{ details.model }}{{ details.effort ? ` (${details.effort})` : "" }}</dd></template>
        <template v-if="details.latency"><dt>{{ t.latency }}</dt><dd>{{ details.latency }}</dd></template>
        <template v-if="details.ttft"><dt>{{ t.ttft }}</dt><dd>{{ details.ttft }}</dd></template>
        <template v-if="details.tps"><dt>{{ t.speed }}</dt><dd>{{ details.tps }}</dd></template>
        <template v-if="details.tokens"><dt>{{ t.totalTokens }}</dt><dd>{{ details.tokens }}</dd></template>
        <template v-if="details.calls"><dt>{{ t.calls }}</dt><dd>{{ details.calls }}</dd></template>
        <template v-if="details.checkpoint"><dt>{{ t.checkpoint }}</dt><dd>{{ details.checkpoint }}</dd></template>
      </dl>
    </HoverCardContent>
  </HoverCard>
</template>
