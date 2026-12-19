<script setup lang="ts">
import { ref } from "vue";
import { CheckCircle2Icon, ChevronDownIcon, ClockIcon, WrenchIcon } from "@lucide/vue";
import { CodeBlock, CodeBlockContent } from "@/components/ui/code-block";
import { useCopy } from "./copy";

defineProps<{ prefix?: string; tools: readonly string[]; results?: readonly string[] }>();

const t = useCopy();
const openMap = ref<Record<string, boolean>>({});

function toggle(key: string) {
  openMap.value = { ...openMap.value, [key]: !openMap.value[key] };
}

function formatOutput(raw?: string) {
  if (!raw) return "(empty)";
  const trimmed = raw.trim();
  if ((trimmed.startsWith("{") && trimmed.endsWith("}")) || (trimmed.startsWith("[") && trimmed.endsWith("]"))) {
    try {
      return JSON.stringify(JSON.parse(trimmed), null, 2);
    } catch {
      return raw;
    }
  }
  return raw;
}
</script>

<template>
  <div class="agent-tools touch-manipulation" role="region" aria-label="Tools used">
    <article
      v-for="(tool, index) in tools"
      :key="`${tool}-${index}`"
      class="agent-tool-card"
      :data-open="!!openMap[`${tool}-${index}`]"
    >
      <button
        type="button"
        class="agent-tool-trigger touch-manipulation"
        :disabled="results?.[index] === undefined"
        :aria-expanded="results?.[index] !== undefined ? !!openMap[`${tool}-${index}`] : undefined"
        @click="results?.[index] !== undefined && toggle(`${tool}-${index}`)"
        @dblclick.prevent
      >
        <WrenchIcon aria-hidden="true" />
        <span class="agent-tool-name"><code>{{ tool }}</code></span>
        <span class="agent-tool-badge" :data-state="results?.[index] !== undefined ? 'completed' : 'running'">
          <CheckCircle2Icon v-if="results?.[index] !== undefined" aria-hidden="true" />
          <ClockIcon v-else aria-hidden="true" />
          {{ results?.[index] !== undefined ? t.done : t.running }}
        </span>
        <ChevronDownIcon v-if="results?.[index] !== undefined" class="agent-tool-chevron" aria-hidden="true" />
      </button>
      <div
        v-if="results?.[index] !== undefined"
        class="agent-collapsible"
        :data-open="!!openMap[`${tool}-${index}`]"
        :aria-hidden="!openMap[`${tool}-${index}`]"
      >
        <div class="agent-collapsible-inner">
          <div class="agent-tool-body">
            <span class="agent-tool-section-label">{{ t.result }}</span>
            <CodeBlock size="sm">
              <CodeBlockContent wrap class="max-h-64 break-all">{{ formatOutput(results[index]) }}</CodeBlockContent>
            </CodeBlock>
          </div>
        </div>
      </div>
    </article>
  </div>
</template>
