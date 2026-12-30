<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Check, Copy as CopyIcon, Pencil, Plus, Trash2 } from "@lucide/vue";
import { canEnterKey } from "@workbench/api-client";
import {
  apiGroups, authLocked, copyDeviceCode, defaultBaseUrls, discoveryChange, discoveryReset, names, standaloneProviders,
  type Personal, type PersonalState, type ProviderType, type RuntimeTestResult, type SavedProvider, type StandaloneProvider,
} from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import DiscoveryFields from "./DiscoveryFields.vue";
import ServerProviderItem from "./ServerProviderItem.vue";

const props = defineProps<{ ui: PersonalState; api?: Personal; t: Copy; disabled: boolean }>();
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
const editEnabled = ref(true);
const editModels = ref("");
const editBusy = ref(false);
const editError = ref("");

const runtimeMode = ref<"local" | "remote">(props.ui.runtime?.mode ?? (props.ui.server?.managed ? "remote" : "local"));
const runtimeUrl = ref(props.ui.runtime?.remote_url || "http://127.0.0.1:2026");
const runtimeKey = ref("");
const runtimeTesting = ref(false);
const runtimeApplying = ref(false);
const runtimeTest = ref<RuntimeTestResult | null>(null);
const runtimeFeedback = ref<{ status: "ok" | "error"; text: string } | null>(null);

watch(
  () => props.ui.runtime,
  next => {
    if (!next) return;
    runtimeMode.value = next.mode;
    if (next.remote_url) runtimeUrl.value = next.remote_url;
  },
  { immediate: true },
);

const allowLocalRuntime = computed(() => props.ui.runtime?.capabilities.allow_local_runtime ?? true);
const allowRemoteSwitch = computed(() => props.ui.runtime?.capabilities.allow_remote_switch ?? true);
const detectedAegraVersion = computed(
  () => runtimeTest.value?.version || props.ui.runtime?.remote_version || props.ui.server?.remote_version || null,
);
const remoteLabel = computed(() =>
  detectedAegraVersion.value
    ? `${props.t.runtimeRemote} (Aegra v${detectedAegraVersion.value})`
    : `${props.t.runtimeRemote} (Aegra)`,
);

async function runRuntimeTest() {
  if (!props.api) return;
  runtimeTesting.value = true;
  runtimeFeedback.value = null;
  const res = await props.api.testRuntime(
    runtimeUrl.value,
    runtimeKey.value.trim() ? runtimeKey.value.trim() : undefined,
  );
  runtimeTesting.value = false;
  if (res.ok && res.result) {
    runtimeTest.value = res.result;
    if (res.result.connected) {
      const ver = res.result.version ? `Aegra v${res.result.version}` : "Aegra";
      const ms = res.result.latency_ms != null ? ` · ${Math.round(res.result.latency_ms)}ms` : "";
      const prov = res.result.provider_count != null ? ` · ${res.result.provider_count} ${props.t.runtimeProvidersCount}` : "";
      runtimeFeedback.value = { status: "ok", text: `${props.t.runtimeConnectedLabel} (${ver}${ms}${prov})` };
    } else {
      runtimeFeedback.value = { status: "error", text: res.result.error || props.t.runtimeDisconnectedLabel };
    }
  } else {
    runtimeFeedback.value = { status: "error", text: res.error || props.t.runtimeDisconnectedLabel };
  }
}

async function applyRuntime() {
  if (!props.api) return;
  runtimeApplying.value = true;
  runtimeFeedback.value = null;
  const res = await props.api.switchRuntime({
    mode: runtimeMode.value,
    ...(runtimeMode.value === "remote"
      ? {
          remote_url: runtimeUrl.value.trim(),
          ...(runtimeKey.value.trim() ? { remote_api_key: runtimeKey.value.trim() } : {}),
        }
      : {}),
  });
  runtimeApplying.value = false;
  if (res.ok) {
    runtimeKey.value = "";
    runtimeFeedback.value = { status: "ok", text: props.t.runtimeApplied };
  } else {
    runtimeFeedback.value = { status: "error", text: res.error || "Failed to switch runtime." };
  }
}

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
  editEnabled.value = item.discovery_enabled;
  editModels.value = item.models.join("\n");
  editError.value = "";
}

function cancelEdit() {
  editingId.value = null;
  editError.value = "";
}

async function submitEdit(item: SavedProvider, reset = false) {
  if (!props.api) return;
  editBusy.value = true;
  editError.value = "";
  const result = await props.api.updateProvider(item.id, reset ? discoveryReset : {
    name: editName.value,
    base_url: editBaseUrl.value,
    ...(editKey.value.trim() ? { api_key: editKey.value } : {}),
    ...discoveryChange(item, editEnabled.value, editModels.value),
  });
  editBusy.value = false;
  if (result.ok) {
    editingId.value = null;
    editKey.value = "";
  } else {
    editError.value = result.error || "Failed to update provider.";
  }
}

function connect(event: Event, provider: StandaloneProvider) {
  const form = event.currentTarget as HTMLFormElement;
  void props.api?.connect(provider, String(new FormData(form).get("secret") || ""));
  form.reset();
}
</script>

<template>
  <div class="agent-settings-page">
    <header class="agent-settings-head">
      <h2>{{ t.settings }}</h2>
      <p>{{ t.settingsHint }}</p>
    </header>
    <label class="agent-language">{{ t.language }}
          <select :value="ui.locale" @change="api?.setLocale(($event.target as HTMLSelectElement).value === 'ko' ? 'ko' : 'en')">
            <option value="en">English</option><option value="ko">한국어</option>
          </select>
        </label>
        <!-- A guest has no account to keep settings in. -->
        <div v-if="ui.auth?.guest" class="agent-provider">
          <div class="agent-language">
            <strong>{{ t.guestView }}</strong>
            <Button type="button" variant="outline" size="sm" @click="api?.signOut()">{{ t.signIn }}</Button>
          </div>
          <p>{{ t.guestNotice }}</p>
        </div>
        <template v-else>
        <div v-if="ui.auth?.required" class="agent-provider">
          <div class="agent-language">
            <strong>{{ t.access }}</strong>
            <Button type="button" variant="outline" size="sm" :disabled="disabled" @click="api?.signOut()">{{ t.signOut }}</Button>
          </div>
          <p>{{ t.signedInAs }}{{ ui.auth.user ? " · " + ui.auth.user : "" }}</p>
        </div>

        <section class="agent-runtime-card" :aria-label="t.runtimeConnection">
          <div class="agent-runtime-head">
            <h3>{{ t.runtimeConnection }}</h3>
            <span
              class="agent-runtime-badge"
              :data-status="ui.runtime?.mode === 'remote' ? (ui.runtime?.remote_connected ? 'online' : 'offline') : 'online'"
            >
              {{
                ui.runtime?.mode === "remote"
                  ? `${t.runtimeRemote} · ${ui.runtime?.remote_connected ? t.runtimeConnectedLabel : t.runtimeDisconnectedLabel}`
                  : t.runtimeLocal
              }}
            </span>
          </div>
          <div class="agent-runtime-modes" role="group" :aria-label="t.runtimeConnection">
            <button
              type="button"
              class="agent-runtime-mode"
              :aria-pressed="runtimeMode === 'local'"
              :disabled="!allowLocalRuntime || authLocked(ui)"
              @click="runtimeMode = 'local'; runtimeFeedback = null"
            >
              <strong>{{ t.runtimeLocal }}</strong>
              <small>{{ t.runtimeLocalDesc }}</small>
            </button>
            <button
              type="button"
              class="agent-runtime-mode"
              :aria-pressed="runtimeMode === 'remote'"
              :disabled="authLocked(ui)"
              @click="runtimeMode = 'remote'; runtimeFeedback = null"
            >
              <strong>{{ remoteLabel }}</strong>
              <small>{{ runtimeUrl || "http://127.0.0.1:2026" }}</small>
            </button>
          </div>
          <p v-if="!allowLocalRuntime" class="agent-runtime-status">{{ t.runtimeCloudLocked }}</p>
          <form v-if="runtimeMode === 'remote'" class="agent-runtime-form" @submit.prevent="applyRuntime">
            <Input
              v-model="runtimeUrl"
              :placeholder="t.runtimeRemoteUrl"
              :aria-label="t.runtimeRemoteUrl"
              :disabled="!allowRemoteSwitch || authLocked(ui)"
              required
            />
            <Input
              v-model="runtimeKey"
              type="password"
              autocomplete="off"
              :placeholder="ui.runtime?.has_remote_api_key ? t.runtimeApiKeySaved : t.runtimeApiKey"
              :aria-label="t.runtimeApiKey"
              :disabled="!allowRemoteSwitch || authLocked(ui)"
            />
            <p v-if="runtimeFeedback" class="agent-runtime-status" :data-status="runtimeFeedback.status" role="status">
              {{ runtimeFeedback.text }}
            </p>
            <div class="agent-runtime-actions">
              <Button type="button" variant="outline" size="sm" :disabled="runtimeTesting || authLocked(ui)" @click="runRuntimeTest">
                {{ runtimeTesting ? t.runtimeTesting : t.runtimeTest }}
              </Button>
              <Button type="submit" size="sm" :disabled="runtimeApplying || authLocked(ui)">
                {{ runtimeApplying ? t.runtimeApplying : t.runtimeApply }}
              </Button>
            </div>
          </form>
          <div v-else class="agent-runtime-actions">
            <p v-if="runtimeFeedback" class="agent-runtime-status" :data-status="runtimeFeedback.status" role="status">
              {{ runtimeFeedback.text }}
            </p>
            <Button
              v-if="ui.runtime?.mode !== 'local'"
              type="button"
              size="sm"
              :disabled="runtimeApplying || !allowLocalRuntime || authLocked(ui)"
              @click="applyRuntime"
            >
              {{ runtimeApplying ? t.runtimeApplying : t.runtimeApply }}
            </Button>
          </div>
        </section>

        <div class="agent-providers-head">
          <h3>{{ t.providers }}</h3>
          <Button v-if="!ui.server?.managed" type="button" variant="ghost" size="icon-sm"
            :aria-label="t.addProvider" :title="t.addProvider" :disabled="authLocked(ui)"
            @click="addOpen ? (addOpen = false) : openAdd()">
            <Plus />
          </Button>
        </div>
        <template v-if="ui.server?.managed">
          <p>{{ t.managed }}</p>
          <div v-if="ui.serverProviders?.length" class="agent-provider-items">
            <ServerProviderItem v-for="item in ui.serverProviders" :key="item.id" :item="item" :ui="ui" :api="api" :t="t" />
          </div>
        </template>

        <template v-else>
          <form v-if="addOpen" class="agent-provider-form" @submit.prevent="submitAdd">
            <select :aria-label="t.providerType" :value="addType" @change="onTypeChange(($event.target as HTMLSelectElement).value as ProviderType)">
              <option v-for="group in apiGroups" :key="group" :value="group">{{ names[group] }}</option>
            </select>
            <Input v-model="addName" :placeholder="t.providerNameHint" :aria-label="t.providerName" required />
            <Input v-model="addKey" type="password" autocomplete="off" :placeholder="t.apiKey" :aria-label="t.apiKey" required />
            <Input v-model="addBaseUrl" :placeholder="defaultBaseUrls[addType]" :aria-label="t.baseUrl" />
            <p v-if="addError" role="alert">{{ addError }}</p>
            <div class="agent-provider-form-actions">
              <Button type="button" variant="ghost" size="sm" @click="addOpen = false">{{ t.cancelEdit }}</Button>
              <Button type="submit" size="sm" :disabled="addBusy">{{ addBusy ? t.pending : t.save }}</Button>
            </div>
          </form>

          <div v-for="group in apiGroups" :key="group" class="agent-provider-group">
            <div class="agent-provider-group-head">
              <i class="provider-mark" :data-provider="group" aria-hidden="true" />
              <span>{{ names[group] }}</span>
              <Button type="button" variant="ghost" size="icon-sm"
                :aria-label="`${t.addProvider} (${names[group]})`" :title="t.addProvider" :disabled="authLocked(ui)"
                @click="openAdd(group)">
                <Plus />
              </Button>
            </div>
            <p v-if="!groupItems(group).length" class="agent-provider-empty">{{ t.noGroupProviders }}</p>
            <div v-else class="agent-provider-items">
              <div v-for="item in groupItems(group)" :key="item.id" class="agent-provider-item">
                <div class="agent-provider-item-row">
                  <label>
                    <input type="checkbox" :checked="item.enabled"
                      :disabled="authLocked(ui) || (disabled && !ui.reconnect && ui.model.provider === item.id)"
                      @change="api?.toggleSaved(item.id, ($event.target as HTMLInputElement).checked)" />
                    <span class="agent-provider-item-name">{{ item.name }}</span>
                    <small v-if="ui.connections[item.id]?.busy">{{ t.pending }}</small>
                    <small v-else-if="count(item.id)">{{ count(item.id) }} {{ t.models }}</small>
                  </label>
                  <div class="agent-provider-item-actions">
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
                <form v-if="editingId === item.id" class="agent-provider-form" @submit.prevent="submitEdit(item)">
                  <Input v-model="editName" :placeholder="t.providerName" :aria-label="t.providerName" required />
                  <Input v-model="editKey" type="password" autocomplete="off" :placeholder="t.apiKeyOptional" :aria-label="t.apiKey" />
                  <Input v-model="editBaseUrl" :placeholder="defaultBaseUrls[item.type]" :aria-label="t.baseUrl" />
                  <DiscoveryFields v-model:enabled="editEnabled" v-model:text="editModels" :t="t" />
                  <p v-if="editError" role="alert">{{ editError }}</p>
                  <div class="agent-provider-form-actions">
                    <Button v-if="item.customized" type="button" variant="ghost" size="sm" :disabled="editBusy"
                      @click="submitEdit(item, true)">{{ t.discoveryReset }}</Button>
                    <Button type="button" variant="ghost" size="sm" @click="cancelEdit">{{ t.cancelEdit }}</Button>
                    <Button type="submit" size="sm" :disabled="editBusy">{{ editBusy ? t.pending : t.save }}</Button>
                  </div>
                </form>
              </div>
            </div>
          </div>

          <div v-for="p in standaloneProviders" :key="p" class="agent-provider">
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
          <p>{{ t.savedStoreHint }}</p><p>{{ t.safety }}</p>
        </template>
        <p v-if="api?.localDevices">{{ t.deviceStore }}</p>
        </template>
      <p v-if="ui.error" role="alert">{{ ui.error }}</p>
  </div>
</template>
