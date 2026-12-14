<script setup lang="ts">
import { WrenchIcon } from "@lucide/vue";
import { CodeBlock, CodeBlockContent } from "@/components/ui/code-block";
import {
  Trace, TraceCollapsible, TraceCollapsibleContent, TraceCollapsibleTrigger, TraceIcon, TraceLine, TraceTitle,
} from "@/components/ui/trace";

defineProps<{ prefix?: string; tools: readonly string[]; results?: readonly string[] }>();
</script>

<template>
  <Trace class="min-w-0 max-w-full touch-manipulation" aria-label="Tools used">
    <template v-for="(tool, index) in tools" :key="`${tool}-${index}`">
      <TraceCollapsible v-if="results?.[index] !== undefined">
        <TraceCollapsibleTrigger class="touch-manipulation" @dblclick.prevent>
          <TraceLine>
            <TraceIcon><WrenchIcon /></TraceIcon>
            <TraceTitle>{{ prefix || "Ran" }} {{ tool }}</TraceTitle>
          </TraceLine>
        </TraceCollapsibleTrigger>
        <TraceCollapsibleContent class="min-w-0">
          <CodeBlock size="sm">
            <CodeBlockContent wrap class="max-h-64 break-all">{{ results[index] || "(empty)" }}</CodeBlockContent>
          </CodeBlock>
        </TraceCollapsibleContent>
      </TraceCollapsible>
      <TraceLine v-else>
        <TraceIcon><WrenchIcon /></TraceIcon>
        <TraceTitle>{{ prefix || "Ran" }} {{ tool }}</TraceTitle>
      </TraceLine>
    </template>
  </Trace>
</template>
