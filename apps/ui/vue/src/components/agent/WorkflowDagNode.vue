<script setup lang="ts">
import { useCopy } from "./copy";
import { Handle, Position } from "@xyflow/vue";
import {
  ActivityIcon, AlertCircleIcon, CheckIcon, CircleIcon, FileJsonIcon, MinusIcon, ShieldCheckIcon, XIcon,
} from "@lucide/vue";

import type { WorkflowNode } from "@workbench/design-tokens/workflow";

defineProps<{ node: WorkflowNode }>();
const emit = defineEmits<{ inspect: [button: HTMLButtonElement] }>();
const icons = {
  pending: CircleIcon, running: ActivityIcon, waiting: ShieldCheckIcon, done: CheckIcon,
  rejected: XIcon, cancelled: MinusIcon, failed: AlertCircleIcon, skipped: MinusIcon,
};
const t = useCopy();
</script>

<template>
  <div>
    <Handle id="top" type="target" :position="Position.Top" />
    <Handle id="left" type="target" :position="Position.Left" />
    <button type="button" class="pipeline-node nodrag nopan" :data-stage="node.id" :data-state="node.state"
      :data-kind="node.kind" aria-haspopup="dialog" @click="emit('inspect', $event.currentTarget as HTMLButtonElement)">
      <span class="pipeline-marker" aria-hidden="true">
        <component :is="node.kind === 'artifact' ? FileJsonIcon : icons[node.state]" />
      </span>
      <span class="pipeline-node-copy">
        <strong>{{ node.label }}</strong><small>{{ t[node.state === "pending" ? "queued" : node.state] }}</small>
      </span>
    </button>
    <Handle id="bottom" type="source" :position="Position.Bottom" />
    <Handle id="right" type="source" :position="Position.Right" />
  </div>
</template>
