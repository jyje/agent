<script setup lang="ts">
import type { Copy } from "@workbench/design-tokens/locale";
import { Textarea } from "@/components/ui/textarea";

defineProps<{ t: Copy }>();
const enabled = defineModel<boolean>("enabled", { required: true });
const text = defineModel<string>("text", { required: true });
</script>

<template>
  <label class="agent-provider-discovery">
    <input v-model="enabled" type="checkbox" />
    {{ t.discoveryToggle }}
  </label>
  <label class="agent-provider-added">
    <span>{{ t.addedModels }}</span>
    <Textarea v-model="text" rows="3" spellcheck="false" :placeholder="t.addedModelsHint" />
  </label>
</template>
