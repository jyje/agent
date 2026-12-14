<script setup lang="ts">
defineProps<{ id: string; state: string; sources: readonly string[] }>();
</script>

<template>
  <div class="scenario-details">
    <code>{{ id }}</code>
    <details>
      <summary>Agent state</summary>
      <pre aria-label="Agent state data">{{ state }}</pre>
    </details>
    <details>
      <summary>Source paths</summary>
      <ul><li v-for="path in sources" :key="path"><code>{{ path }}</code></li></ul>
    </details>
  </div>
</template>
