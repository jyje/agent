<script setup lang="ts">
import { useCopy } from "./copy";

import type { WorkflowNode } from "@workbench/design-tokens/workflow";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";

defineProps<{ node?: WorkflowNode }>();
const emit = defineEmits<{ close: []; restoreFocus: [event: Event] }>();
const t = useCopy();
</script>

<template>
  <Sheet :open="!!node" @update:open="open => { if (!open) emit('close') }">
    <SheetContent side="right" class="w-full gap-0 sm:max-w-md" @close-auto-focus="emit('restoreFocus', $event)">
      <SheetHeader class="border-b pr-12">
        <SheetTitle>{{ node?.label ?? "Workflow node" }}</SheetTitle>
        <SheetDescription><code>{{ node?.id }}</code></SheetDescription>
      </SheetHeader>
      <div v-if="node" class="min-h-0 space-y-5 overflow-y-auto p-4">
        <section :aria-label="t.status" class="space-y-2">
          <h3 class="font-medium">{{ t.status }}</h3>
          <p class="font-medium" aria-live="polite">
            {{ node.blocked ? t.blocked : t[node.state === "pending" ? "queued" : node.state] }}
          </p>
        </section>
        <section v-if="node.dependencies?.length" :aria-label="t.dependsOn" class="space-y-2">
          <h3 class="font-medium">{{ t.dependsOn }}</h3>
          <ul class="list-disc space-y-1 pl-5 text-sm">
            <li v-for="dep of node.dependencies" :key="dep">{{ dep }}</li>
          </ul>
        </section>
        <section :aria-label="t.log" class="space-y-2">
          <h3 class="font-medium">{{ t.log }}</h3>
          <ol v-if="node.logs?.length" class="space-y-2 rounded-md border bg-muted/35 p-3">
            <li v-for="(entry, index) of node.logs" :key="index" class="break-words">
              <time v-if="entry.timestamp" :datetime="entry.timestamp" class="block text-xs text-muted-foreground">
                {{ new Date(entry.timestamp).toLocaleString(t.languageTag) }}
              </time>
              {{ entry.message }}
            </li>
          </ol>
          <p v-else class="text-muted-foreground">{{ t.noLog }}</p>
        </section>
        <section :aria-label="t.artifacts" class="space-y-2">
          <h3 class="font-medium">{{ t.artifacts }}</h3>
          <template v-if="node.artifacts?.length">
            <details v-for="artifact of node.artifacts" :key="artifact.name" open class="rounded-md border bg-muted/35 p-3">
              <summary class="cursor-pointer break-all font-medium">{{ artifact.name }}</summary>
              <pre class="mt-2 whitespace-pre-wrap break-words text-xs">{{ artifact.content || "(empty)" }}</pre>
            </details>
          </template>
          <p v-else class="text-muted-foreground">{{ t.noArtifacts }}</p>
        </section>
      </div>
    </SheetContent>
  </Sheet>
</template>
