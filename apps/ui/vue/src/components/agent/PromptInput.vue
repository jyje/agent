<script setup lang="ts">
import { computed, ref } from "vue";
import { ArrowUpIcon, FileTextIcon, LoaderCircleIcon, PlusIcon, SquareIcon, XIcon } from "@lucide/vue";
import {
  attachmentAccept, attachmentPrompt, promptLimit, readAttachments, submitStatus,
  type Kind, type PromptAttachment,
} from "@workbench/api-client";
import { authLocked, type Personal, type PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from "@/components/ui/input-group";
import EffortPicker from "./EffortPicker.vue";
import ModelPicker from "./ModelPicker.vue";

// Follows the shadcn-vue AI Elements Prompt Input pattern: attachments on top, the textarea,
// then attach, model and effort menus, and a submit button that turns into stop while a run is active.
const props = defineProps<{
  ui: PersonalState; api?: Personal; t: Copy; kind: Kind; ready: boolean; busy: boolean; active: boolean;
  submit: (prompt: string) => Promise<boolean | undefined>;
}>();
const emit = defineEmits<{ settings: [] }>();
const text = defineModel<string>({ required: true });
const files = ref<PromptAttachment[]>([]);
const notice = ref("");
const picker = ref<HTMLInputElement>();
const status = computed(() => submitStatus(props.busy, props.active));
const locked = computed(() => !props.ready || authLocked(props.ui) || !!props.ui.reconnect);
const prompt = computed(() => attachmentPrompt(text.value, files.value));
const tooLong = computed(() => prompt.value.length > promptLimit);
const canSend = computed(() => !locked.value && status.value === "ready" && !!prompt.value && !tooLong.value);

async function onSubmit() {
  if (!canSend.value) return;
  if (await props.submit(prompt.value)) {
    files.value = [];
    notice.value = "";
  }
}
async function attach(event: Event) {
  const input = event.target as HTMLInputElement;
  if (input.files?.length) {
    const result = await readAttachments(Array.from(input.files), files.value);
    files.value = result.files;
    notice.value = result.rejected.length ? `${props.t.rejectedFiles} ${result.rejected.join(", ")}` : "";
  }
  input.value = "";
}
function onKeydown(event: KeyboardEvent) {
  // Korean and other IME input confirms a syllable with Enter, so wait until composition ends.
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (canSend.value) (event.target as HTMLTextAreaElement).form?.requestSubmit();
  }
}
</script>

<template>
  <form @submit.prevent="onSubmit">
    <input ref="picker" type="file" multiple hidden :accept="attachmentAccept" @change="attach">
    <InputGroup class="workbench-composer rounded-2xl bg-card">
      <InputGroupAddon v-if="files.length" align="block-start" class="flex-wrap">
        <span v-for="file in files" :key="file.id" class="prompt-attachment">
          <FileTextIcon aria-hidden="true" />
          <span :title="file.name">{{ file.name }}</span>
          <button type="button" :aria-label="`${t.removeFile} ${file.name}`"
            @click="files = files.filter(item => item.id !== file.id)"><XIcon /></button>
        </span>
      </InputGroupAddon>
      <InputGroupTextarea v-model="text" class="p-3" :aria-label="t.message" :maxlength="promptLimit" :rows="2"
        :disabled="!ready" :placeholder="kind === 'chat' ? t.chatPrompt : t.pipelinePrompt" @keydown="onKeydown" />
      <InputGroupAddon align="block-end">
        <InputGroupButton type="button" size="icon-sm" variant="outline" class="rounded-full" :aria-label="t.attach"
          :title="t.attach" :disabled="locked || status !== 'ready'" @click="picker?.click()"><PlusIcon /></InputGroupButton>
        <ModelPicker :ui="ui" :api="api" :t="t" :kind="kind" :disabled="!ready || active || busy" @settings="emit('settings')" />
        <EffortPicker :ui="ui" :api="api" :t="t" :disabled="!ready || busy" />
        <InputGroupButton v-if="status === 'streaming'" type="button" size="icon-sm" variant="default" class="rounded-full"
          :aria-label="t.cancel" :title="t.cancel" @click="api?.cancel()"><SquareIcon class="fill-current" /></InputGroupButton>
        <InputGroupButton v-else type="submit" size="icon-sm" variant="default" class="rounded-full"
          :aria-label="status === 'submitted' ? t.sending : t.send" :disabled="!canSend">
          <LoaderCircleIcon v-if="status === 'submitted'" class="animate-spin" /><ArrowUpIcon v-else />
        </InputGroupButton>
      </InputGroupAddon>
    </InputGroup>
    <p v-if="notice || tooLong" role="alert" class="prompt-notice">{{ tooLong ? t.tooLong : notice }}</p>
  </form>
</template>
