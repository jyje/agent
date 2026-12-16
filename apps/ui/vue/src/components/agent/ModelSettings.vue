<script setup lang="ts">
import { ref } from "vue";
import { Check, Copy as CopyIcon, Pencil, Plus, Trash2 } from "@lucide/vue";
import { canEnterKey } from "@workbench/api-client";
import {
  apiGroups, authLocked, copyDeviceCode, defaultBaseUrls, names, standaloneProviders,
  type Personal, type PersonalState, type ProviderType, type SavedProvider, type StandaloneProvider,
} from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";

const props = defineProps<{ ui: PersonalState; api?: Personal; t: Copy; disabled: boolean; open: boolean }>();
const emit = defineEmits<{ close: [] }>();
const copied = ref<Partial<Record<StandaloneProvider, boolean>>>({});

const addOpen = ref(false);
const addType = ref<ProviderType>("openai");
const addName = ref("");
const addBaseUrl = ref("");
const addKey = ref("");
const addBusy = ref(false);
const addError = ref("");

const editingId = ref<string | null>(null);
const editName = ref("");
const editBaseUrl = ref("");
const editKey = ref("");
const editBusy = ref(false);
const editError = ref("");

function copy(p: StandaloneProvider) {
  const code = props.ui.connections[p]?.code;
  if (code) void copyDeviceCode(code, result => { copied.value[p] = result; });
}

const count = (id: string) => props.ui.models.filter(m => m.provider === id).length;
const groupItems = (type: ProviderType) => props.ui.savedProviders.filter(item => item.type === type);

function suggestedName(type: ProviderType) {
  const base = names[type];
  const existing = new Set(props.ui.savedProviders.map(item => item.name.toLowerCase()));
  if (!existing.has(base.toLowerCase())) return base;
  for (let i = 2; i < 100; i++) {
    const candidate = `${base} ${i}`;
    if (!existing.has(candidate.toLowerCase())) return candidate;
  }
  return base;
}

function openAdd(type: ProviderType = "openai") {
  addType.value = type;
  addName.value = suggestedName(type);
  addBaseUrl.value = "";
  addKey.value = "";
  addError.value = "";
  addOpen.value = true;
}

function onTypeChange(next: ProviderType) {
  const prevDefault = suggestedName(addType.value);
  addType.value = next;
  if (!addName.value.trim() || addName.value === prevDefault) {
    addName.value = suggestedName(next);
  }
}

async function submitAdd() {
  if (!props.api) return;
  addBusy.value = true;
  addError.value = "";
  const result = await props.api.addProvider({
    type: addType.value,
    name: addName.value,
    api_key: addKey.value,
    base_url: addBaseUrl.value || undefined,
  });
  addBusy.value = false;
  if (result.ok) {
    addOpen.value = false;
    addKey.value = "";
  } else {
    addError.value = result.error || "Failed to add provider.";
  }
}

function startEdit(item: SavedProvider) {
  editingId.value = item.id;
  editName.value = item.name;
  editBaseUrl.value = item.base_url === defaultBaseUrls[item.type] ? "" : item.base_url;
  editKey.value = "";
  editError.value = "";
}

function cancelEdit() {
  editingId.value = null;
  editError.value = "";
}

async function submitEdit(item: SavedProvider) {
  if (!props.api) return;
  editBusy.value = true;
  editError.value = "";
  const result = await props.api.updateProvider(item.id, {
    name: editName.value,
    base_url: editBaseUrl.value,
    ...(editKey.value.trim() ? { api_key: editKey.value } : {}),
  });
  editBusy.value = false;
  if (result.ok) {
    editingId.value = null;
    editKey.value = "";
  } else {
    editError.value = result.error || "Failed to update provider.";
  }
}

function signIn(event: Event) {
  const form = event.currentTarget as HTMLFormElement;
  void props.api?.signIn(String(new FormData(form).get("token") || ""));
  form.reset();
}

function connect(event: Event, provider: StandaloneProvider) {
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

        <div class="orbit-providers-head">
          <h3>{{ t.providers }}</h3>
          <Button v-if="!ui.server?.managed" type="button" variant="ghost" size="icon-sm"
            :aria-label="t.addProvider" :title="t.addProvider" :disabled="authLocked(ui)"
            @click="addOpen ? (addOpen = false) : openAdd()">
            <Plus />
          </Button>
        </div>
        <p v-if="ui.server?.managed">{{ t.managed }}</p>

        <template v-else>
          <form v-if="addOpen" class="orbit-provider-form" @submit.prevent="submitAdd">
            <select :aria-label="t.providerType" :value="addType" @change="onTypeChange(($event.target as HTMLSelectElement).value as ProviderType)">
              <option v-for="group in apiGroups" :key="group" :value="group">{{ names[group] }}</option>
            </select>
            <Input v-model="addName" :placeholder="t.providerNameHint" :aria-label="t.providerName" required />
            <Input v-model="addKey" type="password" autocomplete="off" :placeholder="t.apiKey" :aria-label="t.apiKey" required />
            <Input v-model="addBaseUrl" :placeholder="defaultBaseUrls[addType]" :aria-label="t.baseUrl" />
            <p v-if="addError" role="alert">{{ addError }}</p>
            <div class="orbit-provider-form-actions">
              <Button type="button" variant="ghost" size="sm" @click="addOpen = false">{{ t.cancelEdit }}</Button>
              <Button type="submit" size="sm" :disabled="addBusy">{{ addBusy ? t.pending : t.save }}</Button>
            </div>
          </form>

          <div v-for="group in apiGroups" :key="group" class="orbit-provider-group">
            <div class="orbit-provider-group-head">
              <i class="provider-mark" :data-provider="group" aria-hidden="true" />
              <span>{{ names[group] }}</span>
              <Button type="button" variant="ghost" size="icon-sm"
                :aria-label="`${t.addProvider} (${names[group]})`" :title="t.addProvider" :disabled="authLocked(ui)"
                @click="openAdd(group)">
                <Plus />
              </Button>
            </div>
            <p v-if="!groupItems(group).length" class="orbit-provider-empty">{{ t.noGroupProviders }}</p>
            <div v-else class="orbit-provider-items">
              <div v-for="item in groupItems(group)" :key="item.id" class="orbit-provider-item">
                <div class="orbit-provider-item-row">
                  <label>
                    <input type="checkbox" :checked="item.enabled"
                      :disabled="authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === item.id)"
                      @change="api?.toggleSaved(item.id, ($event.target as HTMLInputElement).checked)" />
                    <span class="orbit-provider-item-name">{{ item.name }}</span>
                    <small v-if="ui.connections[item.id]?.busy">{{ t.pending }}</small>
                    <small v-else-if="count(item.id)">{{ count(item.id) }} {{ t.models }}</small>
                  </label>
                  <div class="orbit-provider-item-actions">
                    <Button type="button" variant="ghost" size="icon-sm" :aria-label="t.editProvider" :title="t.editProvider"
                      :disabled="authLocked(ui)" @click="editingId === item.id ? cancelEdit() : startEdit(item)">
                      <Pencil />
                    </Button>
                    <Button type="button" variant="ghost" size="icon-sm" :aria-label="t.deleteProvider" :title="t.deleteProvider"
                      :disabled="authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === item.id)"
                      @click="api?.deleteProvider(item.id)">
                      <Trash2 />
                    </Button>
                  </div>
                </div>
                <p v-if="ui.connections[item.id]?.error" role="alert">{{ ui.connections[item.id]?.error }}</p>
                <form v-if="editingId === item.id" class="orbit-provider-form" @submit.prevent="submitEdit(item)">
                  <Input v-model="editName" :placeholder="t.providerName" :aria-label="t.providerName" required />
                  <Input v-model="editKey" type="password" autocomplete="off" :placeholder="t.apiKeyOptional" :aria-label="t.apiKey" />
                  <Input v-model="editBaseUrl" :placeholder="defaultBaseUrls[item.type]" :aria-label="t.baseUrl" />
                  <p v-if="editError" role="alert">{{ editError }}</p>
                  <div class="orbit-provider-form-actions">
                    <Button type="button" variant="ghost" size="sm" @click="cancelEdit">{{ t.cancelEdit }}</Button>
                    <Button type="submit" size="sm" :disabled="editBusy">{{ editBusy ? t.pending : t.save }}</Button>
                  </div>
                </form>
              </div>
            </div>
          </div>

          <div v-for="p in standaloneProviders" :key="p" class="orbit-provider">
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
                  <Input v-if="p === 'nim'" type="password" name="secret" autocomplete="off" :placeholder="t.temporary" required />
                  <Button size="sm" :disabled="ui.connections[p]?.busy">
                    {{ ui.connections[p]?.busy ? t.pending : p === "codex" || p === "copilot" ? t.login : t.connect }}
                  </Button>
                </form>
                <p v-if="ui.connections[p]?.error" role="alert">{{ ui.connections[p]?.error }}</p>
              </template>
            </template>
          </div>
        </template>
        <p>{{ t.savedStoreHint }}</p><p>{{ t.safety }}</p><p v-if="api?.localDevices">{{ t.deviceStore }}</p>
      </template>
      <p v-if="ui.error" role="alert">{{ ui.error }}</p>
    </SheetContent>
  </Sheet>
</template>
