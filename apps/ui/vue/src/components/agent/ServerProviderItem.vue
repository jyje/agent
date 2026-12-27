<script setup lang="ts">
import { computed, ref } from "vue";
import { Pencil, Server } from "@lucide/vue";
import {
  authLocked, discoveryChange, discoveryReset,
  type DiscoveryChange, type DiscoverySettings, type Personal, type PersonalState, type ServerProvider,
} from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import DiscoveryFields from "./DiscoveryFields.vue";

const props = defineProps<{ item: ServerProvider; ui: PersonalState; api?: Personal; t: Copy }>();
const editing = ref(false);
const enabled = ref(true);
const text = ref("");
const busy = ref(false);
const error = ref("");
const settings = computed<DiscoverySettings>(() => ({
  discovery_enabled: props.item.discovery !== "off", models: props.item.added,
}));

function toggle() {
  error.value = "";
  enabled.value = settings.value.discovery_enabled;
  text.value = settings.value.models.join("\n");
  editing.value = !editing.value;
}

async function save(change: DiscoveryChange) {
  if (!props.api) return;
  busy.value = true;
  error.value = "";
  const result = Object.keys(change).length ? await props.api.saveDiscovery(props.item.id, change) : { ok: true };
  busy.value = false;
  if (result.ok) editing.value = false;
  else error.value = result.error || "Failed to update provider.";
}
</script>

<template>
  <div class="agent-provider-item">
    <div class="agent-provider-item-row">
      <Server v-if="item.mark === 'server'" /><i v-else class="provider-mark" :data-provider="item.mark" aria-hidden="true" />
      <span class="agent-provider-item-name">{{ item.name }}</span>
      <small>{{ item.models }} {{ t.models }}</small>
      <div class="agent-provider-item-actions">
        <Button type="button" variant="ghost" size="icon-sm" :aria-label="`${t.editProvider} (${item.name})`"
          :title="t.editProvider" :aria-expanded="editing" :disabled="authLocked(ui)" @click="toggle"><Pencil /></Button>
      </div>
    </div>
    <p v-if="item.discovery === 'failed'" role="alert">{{ t.discoveryFailed }}</p>
    <p v-if="item.discovery === 'off'">{{ t.discoveryOff }}</p>
    <form v-if="editing" class="agent-provider-form" @submit.prevent="save(discoveryChange(settings, enabled, text))">
      <DiscoveryFields v-model:enabled="enabled" v-model:text="text" :t="t" />
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="agent-provider-form-actions">
        <Button v-if="item.customized" type="button" variant="ghost" size="sm" :disabled="busy"
          @click="save(discoveryReset)">{{ t.discoveryReset }}</Button>
        <Button type="button" variant="ghost" size="sm" @click="toggle">{{ t.cancelEdit }}</Button>
        <Button type="submit" size="sm" :disabled="busy">{{ busy ? t.pending : t.save }}</Button>
      </div>
    </form>
  </div>
</template>
