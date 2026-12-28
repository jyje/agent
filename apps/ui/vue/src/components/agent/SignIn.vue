<script setup lang="ts">
import { computed } from "vue";
import type { Personal, PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// Draws the methods that the server lists, so a new method needs no change here.
const props = defineProps<{ ui: PersonalState; api?: Personal; t: Copy }>();
const methods = computed(() => props.ui.auth?.methods ?? []);
const error = computed(() => props.ui.auth?.error ?? "");

function submit(event: Event) {
  const form = event.currentTarget as HTMLFormElement;
  void props.api?.signIn(String(new FormData(form).get("token") || ""));
  form.reset();
}
</script>

<template>
  <main class="agent-sign-in">
    <section class="agent-sign-in-card" aria-labelledby="sign-in-title">
      <span class="workbench-logo" aria-hidden="true" />
      <h1 id="sign-in-title">{{ t.signInTitle }}</h1>
      <p v-if="error" role="alert">{{ t.signInErrors[error] ?? error }}</p>
      <template v-for="(method, index) in methods" :key="method.id">
        <div v-if="index > 0" class="agent-sign-in-or">{{ t.signInOr }}</div>
        <div v-if="method.id === 'guest'" class="agent-sign-in-guest">
          <Button type="button" variant="outline" size="lg" :disabled="ui.auth?.busy" @click="api?.enterGuest()">{{ t.guestEnter }}</Button>
          <small>{{ t.guestHint }}</small>
        </div>
        <Button v-else-if="method.url" type="button" size="lg" :disabled="ui.auth?.busy" @click="api?.startSignIn(method)">
          {{ t.signInWith.replace("{name}", method.label || method.id) }}
        </Button>
        <form v-else @submit.prevent="submit">
          <label for="sign-in-token">{{ t.accessToken }}</label>
          <Input id="sign-in-token" name="token" type="password" autocomplete="off" required />
          <Button :variant="methods.length > 1 ? 'outline' : 'default'" size="lg" :disabled="ui.auth?.busy">
            {{ ui.auth?.busy ? t.pending : t.signIn }}
          </Button>
        </form>
      </template>
    </section>
    <label class="agent-language">{{ t.language }}
      <select :value="ui.locale" @change="api?.setLocale(($event.target as HTMLSelectElement).value === 'ko' ? 'ko' : 'en')">
        <option value="en">English</option><option value="ko">한국어</option>
      </select>
    </label>
  </main>
</template>
