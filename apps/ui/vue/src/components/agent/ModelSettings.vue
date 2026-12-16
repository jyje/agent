<script setup lang="ts">
import { ref } from "vue";
import { Check, Copy as CopyIcon } from "@lucide/vue";
import { canEnterKey } from "@workbench/api-client";
import { authLocked, copyDeviceCode, external, names, type Personal, type PersonalState, type External } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";

const props = defineProps<{ ui: PersonalState; api?: Personal; t: Copy; disabled: boolean; open: boolean }>();
const emit = defineEmits<{ close: [] }>();
const copied = ref<Partial<Record<External, boolean>>>({});
function copy(p: External) {
  const code = props.ui.connections[p]?.code;
  if (code) void copyDeviceCode(code, result => { copied.value[p] = result; });
}
const count = (p: External) => props.ui.models.filter(m => m.provider === p).length;
function signIn(event: Event) {
  const form = event.currentTarget as HTMLFormElement;
  void props.api?.signIn(String(new FormData(form).get("token") || ""));
  form.reset();
}
function connect(event: Event, provider: External) {
  const form = event.currentTarget as HTMLFormElement;
  void props.api?.connect(provider, String(new FormData(form).get("secret") || ""));
  form.reset();
}
</script>

<template>
  <Sheet :open="open" @update:open="v => { if (!v) emit('close') }">
    <SheetContent class="orbit-sheet">
      <SheetHeader>
        <SheetTitle>{{ t.settings }}</SheetTitle>
        <SheetDescription>{{ t.settingsHint }}</SheetDescription>
      </SheetHeader>
      <template v-if="open">
        <label class="orbit-language">{{ t.language }}
          <select :value="ui.locale" @change="api?.setLocale(($event.target as HTMLSelectElement).value === 'ko' ? 'ko' : 'en')">
            <option value="en">English</option><option value="ko">한국어</option>
          </select>
        </label>
        <div v-if="ui.auth?.required" class="orbit-provider">
          <div class="orbit-language">
            <strong>{{ t.access }}</strong>
            <Button v-if="ui.auth.authenticated" type="button" variant="outline" size="sm" :disabled="disabled" @click="api?.signOut()">{{ t.signOut }}</Button>
          </div>
          <p v-if="ui.auth.authenticated">{{ t.signedInAs }}{{ ui.auth.user ? " · " + ui.auth.user : "" }}</p>
          <form v-else @submit.prevent="signIn">
            <Input type="password" name="token" autocomplete="off" :placeholder="t.accessToken" required />
            <Button size="sm" :disabled="ui.auth.busy">{{ ui.auth.busy ? t.pending : t.signIn }}</Button>
          </form>
          <p v-if="ui.auth.error" role="alert">{{ ui.auth.error }}</p>
        </div>
        <h3>{{ t.providers }}</h3>
        <p v-if="ui.server?.managed">{{ t.managed }}</p>
        <div v-for="p in ui.server?.managed ? [] : external" :key="p" class="orbit-provider">
          <label><i class="provider-mark" :data-provider="p" aria-hidden="true" />{{ names[p] }}
            <small v-if="count(p)">{{ count(p) }} {{ t.models }}</small>
            <input type="checkbox" :checked="!!ui.connections[p]?.enabled" :disabled="authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === p)"
              @change="api?.toggle(p, ($event.target as HTMLInputElement).checked)" />
          </label>
          <template v-if="ui.connections[p]?.enabled">
            <p v-if="!canEnterKey(ui.trustPrivateHttp)">{{ t.secure }}</p>
            <template v-else-if="!count(p)">
              <p v-if="ui.connections[p]?.code">
                <a :href="ui.connections[p]?.url" target="_blank" rel="noreferrer">{{ ui.connections[p]?.url }}</a>
                <Button type="button" variant="outline" class="device-code" :aria-label="copied[p] ? t.copied : t.copyCode" @click="copy(p)">
                  <code>{{ ui.connections[p]?.code }}</code><Check v-if="copied[p]" /><CopyIcon v-else />
                </Button>
                <small role="status">{{ copied[p] ? t.copied : copied[p] === false ? t.copyFailed : "" }}</small>
              </p>
              <form v-else @submit.prevent="connect($event,p)">
                <Input v-if="p === 'openai' || p === 'anthropic' || p === 'nim'" type="password" name="secret" autocomplete="off" :placeholder="t.temporary" required />
                <Button size="sm" :disabled="ui.connections[p]?.busy">
                  {{ ui.connections[p]?.busy ? t.pending : p === "codex" || p === "copilot" ? t.login : t.connect }}
                </Button>
              </form>
              <p v-if="ui.connections[p]?.error" role="alert">{{ ui.connections[p]?.error }}</p>
            </template>
          </template>
        </div>
        <p>{{ t.safety }}</p><p v-if="api?.localDevices">{{ t.deviceStore }}</p>
      </template>
      <p v-if="ui.error" role="alert">{{ ui.error }}</p>
    </SheetContent>
  </Sheet>
</template>
