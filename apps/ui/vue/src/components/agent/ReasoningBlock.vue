<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";
import { BrainIcon, ChevronDownIcon } from "@lucide/vue";
import type { Copy } from "@workbench/design-tokens/locale";
import ReplyMarkdown from "@/components/agent/ReplyMarkdown.vue";

const props = defineProps<{
  reasoning?: string;
  streaming?: boolean;
  durationMs?: number | null;
  t: Copy;
}>();

const open = ref(!!props.streaming);
const userToggled = ref(false);
let collapseTimer: ReturnType<typeof setTimeout> | undefined;

watch(
  () => props.streaming,
  (active, prev) => {
    clearTimeout(collapseTimer);
    if (active) {
      if (!userToggled.value) open.value = true;
    } else if (prev && !userToggled.value) {
      collapseTimer = setTimeout(() => {
        open.value = false;
      }, 450);
    }
  },
);

onUnmounted(() => clearTimeout(collapseTimer));

function toggle() {
  clearTimeout(collapseTimer);
  userToggled.value = true;
  open.value = !open.value;
}

const summary = computed(() => {
  if (props.streaming) return props.t.thinking;
  if (props.durationMs != null && props.durationMs >= 100) {
    const label = props.durationMs < 1000
      ? `${Math.round(props.durationMs)}ms`
      : `${(props.durationMs / 1000).toFixed(1)}s`;
    return `${props.t.thoughtFor} ${label}`;
  }
  return props.t.thoughtFewSeconds;
});
</script>

<template>
  <section v-if="reasoning || streaming" class="orbit-reasoning" :data-open="open" :aria-label="t.reasoningLabel">
    <button type="button" class="orbit-reasoning-trigger" :aria-expanded="open" @click="toggle">
      <BrainIcon aria-hidden="true" />
      <span :class="{ 'orbit-reasoning-shimmer': streaming }">{{ summary }}</span>
      <ChevronDownIcon class="orbit-reasoning-chevron" aria-hidden="true" />
    </button>
    <div v-if="open && reasoning" class="orbit-reasoning-content">
      <ReplyMarkdown :text="reasoning" />
    </div>
  </section>
</template>
