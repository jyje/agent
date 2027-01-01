<script setup lang="ts">
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";

// Stands in for the whole app until the sign-in state is known.
defineProps<{ loading: string; error: string; busy: boolean; t: Copy }>();
defineEmits<{ retry: [] }>();
</script>

<template>
  <main v-if="error" class="agent-sign-in agent-auth-failed">
    <span class="workbench-logo" aria-hidden="true" />
    <p role="alert">{{ error }}</p>
    <Button type="button" variant="outline" :disabled="busy" @click="$emit('retry')">{{ t.retryConnection }}</Button>
  </main>
  <main v-else class="agent-skeleton" aria-busy="true">
    <p role="status" class="sr-only">{{ loading }}</p>
    <div class="agent-skeleton-rail" aria-hidden="true"><i v-for="n in 6" :key="n" /></div>
    <div aria-hidden="true">
      <div class="agent-skeleton-top"><i /></div>
      <div class="agent-skeleton-body"><i v-for="n in 7" :key="n" /></div>
    </div>
  </main>
</template>
