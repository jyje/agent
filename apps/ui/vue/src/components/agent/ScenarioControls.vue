<script setup lang="ts">
import { ArrowLeftIcon, ArrowRightIcon, PauseIcon, PlayIcon, PlusIcon } from "@lucide/vue";
import { Button } from "@/components/ui/button";

defineProps<{ index: number; scenarios: readonly { title: string; id?: string }[]; playing: boolean; recording: "empty" | "saved" | "unavailable"; recordings: readonly { id: string; label: string }[] }>();
const emit = defineEmits<{ select: [index: number, autoplay?: boolean]; toggle: []; newSession: []; openRecording: [id: string] }>();
</script>

<template>
  <div class="space-y-2">
    <h2 class="text-sm font-semibold">Scenarios <span class="tabular-nums" aria-live="polite">({{ index + 1 }}/{{ scenarios.length }})</span></h2>
    <nav class="flex items-center gap-2" aria-label="Scenario navigation">
      <Button variant="outline" size="icon-sm" aria-label="Previous scenario" :disabled="index === 0"
        @click="emit('select', index - 1)"><ArrowLeftIcon /></Button>
      <Button size="sm" @click="emit('toggle')">
        <PauseIcon v-if="playing" /><PlayIcon v-else /> {{ playing ? "Pause" : "Play" }}
      </Button>
      <Button variant="outline" size="icon-sm" aria-label="Next scenario" :disabled="index === scenarios.length - 1"
        @click="emit('select', index + 1)"><ArrowRightIcon /></Button>
    </nav>
    <Button type="button" variant="outline" size="sm" @click="emit('newSession')"><PlusIcon /> New session</Button>
    <details v-if="recordings.length" class="text-sm">
      <summary class="cursor-pointer">Saved recordings ({{ recordings.length }})</summary>
      <div class="mt-1 grid gap-1">
        <Button v-for="item in recordings" :key="item.id" variant="ghost" size="sm"
          class="h-auto justify-start whitespace-normal text-start" @click="emit('openRecording', item.id)">{{ item.label }}</Button>
      </div>
    </details>
    <p v-if="recording !== 'empty'" class="text-xs text-muted-foreground" role="status">
      {{ recording === "saved" ? "Recording saved on this device." : "This browser could not save the recording." }}
    </p>
    <div class="scenario-list">
      <Button v-for="(item, i) in scenarios" :key="item.id ?? item.title" type="button"
        :data-scenario-id="item.id ?? `chat.legacy.${i + 1}`" :variant="index === i ? 'secondary' : 'ghost'"
        :aria-pressed="index === i" class="h-auto justify-start whitespace-normal text-start"
        @click="emit('select', i, true)">{{ item.title }}</Button>
    </div>
  </div>
</template>
