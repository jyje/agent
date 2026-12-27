<script setup lang="ts">
import { computed, ref } from "vue";
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from "reka-ui";
import { Check, CircleOff, ChevronDown, FlaskConical, Search, Server, Settings } from "@lucide/vue";
import { inference, groupedChoices, providerMark, type Personal, type PersonalState, type Model } from "@workbench/api-client/personal";
import type { Kind } from "@workbench/api-client";
import { modeText, type Copy } from "@workbench/design-tokens/locale";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
const props = defineProps<{ ui: PersonalState; api?: Personal; t: Copy; kind: Kind; disabled: boolean }>();
defineEmits<{ settings: [] }>();
const open = ref(false);
const query = ref("");
const grouped = computed(() => groupedChoices(props.ui, props.kind, query.value));
const hasOptions = computed(() => grouped.value.standalone.length > 0 || grouped.value.groups.length > 0);
const label = (m: Model) => m.provider === "none" ? props.t.none : m.provider === "server" ? props.t.server : m.label;
const icon = (m: Model) => m.provider === "none" ? CircleOff : providerMark(m) === "server" ? Server : m.provider === "fake" ? FlaskConical : undefined;
</script>
<template>
  <div class="model-picker">
    <PopoverRoot :open="open" @update:open="v => { query = ''; open = v }">
      <PopoverTrigger as-child>
        <Button type="button" variant="outline" size="sm" :disabled="disabled" :aria-label="`${label(ui.model)} · ${t.choose}`"
          :title="ui.model.provider === 'none' ? label(ui.model) : `${label(ui.model)} · ${modeText(inference(ui, kind), t)}`">
          <component v-if="icon(ui.model)" :is="icon(ui.model)" /><i v-else class="provider-mark" :data-provider="providerMark(ui.model)" />
          <span>{{ label(ui.model) }}</span><ChevronDown />
        </Button>
      </PopoverTrigger>
      <PopoverPortal>
        <PopoverContent align="end" :side-offset="8" class="agent-menu" :aria-label="t.choose">
          <label><Search /><Input v-model="query" :placeholder="t.search" /></label>
          <div class="model-list">
            <Button v-for="m in grouped.standalone" :key="m.provider + ':' + m.id" type="button" variant="ghost"
              :aria-pressed="ui.model.id === m.id && ui.model.provider === m.provider" @click="api?.choose(m) && (open = false)">
              <component v-if="icon(m)" :is="icon(m)" /><i v-else class="provider-mark" :data-provider="providerMark(m)" />
              <span>{{ label(m) }}<small v-if="m.provider === 'fake'">{{ t.fake }}</small></span>
              <Check v-if="ui.model.provider === m.provider && ui.model.id === m.id" />
            </Button>
            <div v-for="group in grouped.groups" :key="group.provider" class="model-group">
              <div class="model-group-head">
                <Server v-if="group.mark === 'server'" /><i v-else class="provider-mark" :data-provider="group.mark" aria-hidden="true" />
                <span>{{ group.label }}</span>
              </div>
              <Button v-for="m in group.models" :key="m.provider + ':' + m.id" type="button" variant="ghost"
                :aria-pressed="ui.model.id === m.id && ui.model.provider === m.provider" @click="api?.choose(m) && (open = false)">
                <span class="model-option-row">
                  <span class="model-option-name">{{ label(m) }}</span>
                  <small v-if="m.id !== m.label" class="model-slug">{{ m.id }}</small>
                </span>
                <Check v-if="ui.model.provider === m.provider && ui.model.id === m.id" />
              </Button>
            </div>
            <p v-if="!hasOptions">{{ t.empty }}</p>
          </div>
          <Button variant="ghost" @click="open = false; $emit('settings')"><Settings />{{ t.settings }}</Button>
          <small><template v-if="ui.model.provider !== 'none'">{{ modeText(inference(ui, kind), t) }} · </template>{{ t.newThread }}</small>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </div>
</template>
