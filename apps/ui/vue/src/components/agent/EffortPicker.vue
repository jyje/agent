<script setup lang="ts">
import { computed, ref } from "vue";
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from "reka-ui";
import { Check, ChevronDown, Gauge } from "@lucide/vue";
import type { Personal, PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";

// Reasoning effort levels come from the selected model's profile. Models without one keep the menu disabled.
const props = defineProps<{ ui: PersonalState; api?: Personal; t: Copy; disabled: boolean }>();
const open = ref(false);
const levels = computed(() => props.ui.efforts ?? []);
const current = computed(() => props.ui.effort ?? "");
const label = (level: string) => level ? props.t.efforts[level] ?? level : props.t.effortDefault;
function pick(level: string) {
  props.api?.setEffort(level);
  open.value = false;
}
</script>

<template>
  <PopoverRoot v-model:open="open">
    <PopoverTrigger as-child>
      <Button type="button" variant="outline" size="sm" class="effort-picker" :disabled="disabled || !levels.length"
        :aria-label="`${t.effort}: ${label(current)}`" :title="levels.length ? t.effort : t.noEffort">
        <Gauge /><span>{{ label(current) }}</span><ChevronDown />
      </Button>
    </PopoverTrigger>
    <PopoverPortal>
      <PopoverContent align="end" :side-offset="8" class="agent-menu effort-menu" :aria-label="t.effort">
        <strong>{{ t.effort }}</strong>
        <div class="model-list">
          <Button v-for="level in ['', ...levels]" :key="level || 'default'" type="button" variant="ghost"
            :aria-pressed="current === level" @click="pick(level)">
            <span>{{ label(level) }}</span><Check v-if="current === level" />
          </Button>
        </div>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
