<script setup lang="ts">
import { computed, inject, type Ref } from "vue";
import type { ElementNode } from "@comark/vue";
import {
  CodeBlock, CodeBlockActions, CodeBlockContent, CodeBlockCopyButton, CodeBlockHeader, CodeBlockLine, CodeBlockTitle,
  CodeBlockToken, useHighlightedCode,
} from "@/components/ui/code-block";

const props = defineProps<{
  language?: string;
  // The raw pre node: ["pre", attributes, ["code", attributes, text]].
  __node?: ElementNode;
}>();

const code = computed(() => {
  const child = props.__node?.[2];
  return Array.isArray(child) && typeof child[2] === "string" ? child[2] : "";
});
// True while the closing fence has not arrived yet.
const openFence = inject<Ref<string | null>>("markdown-open-fence");
const incomplete = computed(() => openFence?.value?.trimEnd() === code.value.trimEnd());
const lines = useHighlightedCode(code, () => props.language ?? "");
</script>

<template>
  <CodeBlock>
    <CodeBlockHeader>
      <CodeBlockTitle>{{ language || "text" }}</CodeBlockTitle>
      <CodeBlockActions><CodeBlockCopyButton :value="code" :disabled="incomplete" /></CodeBlockActions>
    </CodeBlockHeader>
    <CodeBlockContent>
      <CodeBlockLine v-for="(line, index) in lines" :key="index"><CodeBlockToken v-for="(token, i) in line" :key="i" :token="token" /></CodeBlockLine>
    </CodeBlockContent>
  </CodeBlock>
</template>
