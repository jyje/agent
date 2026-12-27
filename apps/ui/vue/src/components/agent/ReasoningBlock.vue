<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { BrainIcon, ChevronDownIcon } from "@lucide/vue";
import type { Copy } from "@workbench/design-tokens/locale";
import MessageResponse from "@/components/agent/MessageResponse.vue";

const AUTO_CLOSE_DELAY_MS = 850;

const props = defineProps<{
  reasoning?: string;
  streaming?: boolean;
  durationMs?: number | null;
  t: Copy;
}>();

// Start closed on initial mount when streaming so CSS grid-template-rows smoothly glides 0fr -> 1fr.
const open = ref(false);
const userToggled = ref(false);
let collapseTimer: ReturnType<typeof setTimeout> | undefined;
let openFrame: number | undefined;

onMounted(() => {
  if (props.streaming && !userToggled.value) {
    openFrame = requestAnimationFrame(() => {
      open.value = true;
    });
  }
});

watch(
  () => props.streaming,
  (active, prev) => {
    clearTimeout(collapseTimer);
    if (active) {
      if (!userToggled.value) open.value = true;
    } else if (prev && !userToggled.value) {
      collapseTimer = setTimeout(() => {
        open.value = false;
      }, AUTO_CLOSE_DELAY_MS);
    }
  },
);

onUnmounted(() => {
  clearTimeout(collapseTimer);
  if (openFrame !== undefined) cancelAnimationFrame(openFrame);
});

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
  <section v-if="reasoning || streaming" class="agent-reasoning" :data-open="open" :aria-label="t.reasoningLabel">
    <button type="button" class="agent-reasoning-trigger" :aria-expanded="open" @click="toggle">
      <BrainIcon aria-hidden="true" />
      <span :class="{ 'agent-reasoning-shimmer': streaming }">{{ summary }}</span>
      <ChevronDownIcon class="agent-reasoning-chevron" aria-hidden="true" />
    </button>
    <div class="agent-collapsible" :data-open="open && !!reasoning" :aria-hidden="!open">
      <div class="agent-collapsible-inner">
        <div v-if="reasoning" class="agent-reasoning-content">
          <MessageResponse :text="reasoning" :streaming="streaming" />
        </div>
      </div>
    </div>
  </section>
</template>
