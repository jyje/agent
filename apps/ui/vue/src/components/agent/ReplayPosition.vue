<script setup lang="ts">
import { onMounted, onUnmounted, watch } from "vue";
import { holdMessage } from "@workbench/api-client/gallery-playback";
import { useMessageScroller } from "@/components/ui/message-scroller";

// Opens a replay at one message. Only the place that it opens at counts: pausing later must not move the reader.
const props = defineProps<{ messageId?: string }>();
const { scrollToMessage } = useMessageScroller();
let release = () => {};

onMounted(() => {
  const { messageId } = props;
  if (messageId) release = holdMessage(messageId, () => scrollToMessage(messageId, { align: "start", scrollMargin: 48 }));
});
watch(() => props.messageId, messageId => { if (!messageId) release(); }, { flush: "sync" });
onUnmounted(() => release());
</script>

<template><slot /></template>
