<script setup lang="ts">
import { nextTick, ref } from "vue";
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from "reka-ui";
import { Activity, Ellipsis, GitFork, Pencil, Pin, PinOff, Trash2 } from "@lucide/vue";
import type { Session } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";

const props = defineProps<{
  session: Session;
  active: boolean;
  disabled: boolean;
  t: Copy;
}>();

const emit = defineEmits<{
  open: [id: string];
  rename: [id: string, title: string];
  pin: [id: string, pinned: boolean];
  fork: [id: string];
  inspect: [session: Session];
  delete: [id: string];
}>();

const menuOpen = ref(false);
const editing = ref(false);
const draft = ref("");
const inputRef = ref<HTMLInputElement>();

function startRename() {
  menuOpen.value = false;
  draft.value = props.session.title;
  editing.value = true;
  void nextTick(() => {
    inputRef.value?.focus();
    inputRef.value?.select();
  });
}

function commitRename() {
  if (!editing.value) return;
  editing.value = false;
  const cleaned = draft.value.trim();
  if (cleaned && cleaned !== props.session.title) {
    emit("rename", props.session.id, cleaned);
  }
}

function cancelRename() {
  editing.value = false;
}
</script>

<template>
  <div class="orbit-session-item" :data-active="active || undefined">
    <form v-if="editing" class="orbit-session-rename" @submit.prevent="commitRename">
      <input ref="inputRef" v-model="draft" :aria-label="t.rename" maxlength="64"
        @keydown.esc.prevent="cancelRename" @blur="commitRename" />
    </form>
    <template v-else>
      <Button variant="ghost" class="orbit-session-open" :title="session.title"
        :data-status="session.status" :data-kind="session.kind"
        :aria-current="active || undefined" :disabled="disabled"
        @click="emit('open', session.id)">
        <Pin v-if="session.pinned" class="orbit-session-pin" aria-hidden="true" />
        <GitFork v-if="session.forked_from" class="orbit-session-fork" :title="t.forkedFrom" aria-hidden="true" />
        <span>{{ session.title }}</span>
      </Button>
      <PopoverRoot :open="menuOpen" @update:open="v => { menuOpen = v }">
        <PopoverTrigger as-child>
          <Button type="button" variant="ghost" size="icon-sm" class="orbit-session-more"
            :aria-label="t.sessionActions" :title="t.sessionActions" :disabled="disabled"
            @click.stop>
            <Ellipsis />
          </Button>
        </PopoverTrigger>
        <PopoverPortal>
          <PopoverContent align="start" side="right" :side-offset="6" class="orbit-session-menu" :aria-label="t.sessionActions">
            <Button type="button" variant="ghost" @click="startRename">
              <Pencil /><span>{{ t.rename }}</span>
            </Button>
            <Button type="button" variant="ghost" @click="menuOpen = false; emit('pin', session.id, !session.pinned)">
              <PinOff v-if="session.pinned" /><Pin v-else /><span>{{ session.pinned ? t.unpin : t.pin }}</span>
            </Button>
            <Button type="button" variant="ghost" @click="menuOpen = false; emit('fork', session.id)">
              <GitFork /><span>{{ t.forkSession }}</span>
            </Button>
            <Button v-if="session.forked_from" type="button" variant="ghost"
              @click="menuOpen = false; emit('open', session.forked_from)">
              <GitFork /><span>{{ t.openParentSession }}</span>
            </Button>
            <Button type="button" variant="ghost" @click="menuOpen = false; emit('inspect', session)">
              <Activity /><span>{{ t.inspect }}</span>
            </Button>
            <Button type="button" variant="ghost" data-destructive="true" @click="menuOpen = false; emit('delete', session.id)">
              <Trash2 /><span>{{ t.delete }}</span>
            </Button>
          </PopoverContent>
        </PopoverPortal>
      </PopoverRoot>
    </template>
  </div>
</template>
