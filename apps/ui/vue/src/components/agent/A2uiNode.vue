<script setup lang="ts">
import { computed, useId } from "vue";
import type { ComponentNode } from "@a2ui/web_core";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { align, bound, child, children, drawn, justify, safeImageUrl, useNodeProps, type Binding } from "./a2ui";

const props = defineProps<{ node: ComponentNode }>();
const resolved = useNodeProps(() => props.node);
const p = computed(() => resolved.value);
const id = useId();

const text = computed(() => String(bound(p.value.text, "")));
const label = computed(() => String(bound(p.value.label, "")));
const flex = computed(() => ({
  justifyContent: justify[String(p.value.justify ?? "start")],
  alignItems: align[String(p.value.align ?? (props.node.type === "Row" ? "center" : "stretch"))],
}));
const field = computed(() => p.value.value as Binding<unknown> | undefined);
const options = computed(() => (Array.isArray(p.value.options) ? p.value.options : []) as { label: Binding<string>; value: string }[]);
const selected = computed(() => {
  const value = field.value?.value;
  return Array.isArray(value) ? value.map(String) : value === undefined || value === null ? [] : [String(value)];
});
const single = computed(() => p.value.variant !== "multipleSelection");
const action = computed(() => (typeof p.value.action === "function" ? p.value.action as () => void : undefined));
const imageUrl = computed(() => safeImageUrl(String(bound(p.value.url, ""))));
const imageSize: Record<string, string> = {
  icon: "size-6", avatar: "size-10 rounded-full", smallFeature: "h-16", mediumFeature: "h-32", largeFeature: "h-48", header: "h-40 w-full",
};

function pick(value: string) {
  const current = selected.value;
  if (single.value) field.value?.set?.([value]);
  else field.value?.set?.(current.includes(value) ? current.filter(item => item !== value) : [...current, value]);
}
</script>

<template>
  <!-- A component that has not arrived yet holds its place and draws nothing. -->
  <template v-if="node.state === 'resolved' && !drawn.has(node.type)">
    <p class="text-xs text-muted-foreground" role="note">{{ node.type }} is not drawn by this renderer.</p>
  </template>
  <template v-else-if="node.state === 'unknown-type'">
    <p class="text-xs text-muted-foreground" role="note">{{ node.type }} is not in the basic catalog.</p>
  </template>

  <div v-else-if="node.type === 'Card'" :data-a2ui-id="node.componentId" class="min-w-0 rounded-xl border bg-card p-4 shadow-xs">
    <A2uiNode v-if="child(p.child)" :node="child(p.child)!" />
  </div>

  <div v-else-if="node.type === 'Column' || node.type === 'Row'" :data-a2ui-id="node.componentId"
    class="flex min-w-0 gap-3" :class="node.type === 'Row' ? 'flex-row flex-wrap' : 'flex-col'" :style="flex">
    <A2uiNode v-for="item in children(p.children)" :key="item.id" :node="item" />
  </div>

  <div v-else-if="node.type === 'List'" :data-a2ui-id="node.componentId" role="list" class="flex min-w-0 gap-2"
    :class="p.direction === 'horizontal' ? 'flex-row flex-wrap' : 'flex-col'">
    <div v-for="item in children(p.children)" :key="item.id" role="listitem"><A2uiNode :node="item" /></div>
  </div>

  <p v-else-if="node.type === 'Text'" :data-a2ui-id="node.componentId" class="min-h-[1lh] whitespace-pre-wrap break-words text-sm"
    :class="p.variant === 'caption' ? 'text-xs text-muted-foreground' : ''">{{ text }}</p>

  <img v-else-if="node.type === 'Image' && imageUrl" :data-a2ui-id="node.componentId" :src="imageUrl" :alt="String(bound(p.description, ''))"
    class="max-w-full object-cover" :class="imageSize[String(p.variant ?? 'mediumFeature')]"
    :style="{ objectFit: String(p.fit ?? 'cover').replace('scaleDown', 'scale-down') as 'cover' }" referrerpolicy="no-referrer" />

  <hr v-else-if="node.type === 'Divider'" :data-a2ui-id="node.componentId" class="border-border"
    :class="p.axis === 'vertical' ? 'h-auto self-stretch border-s' : 'w-full border-t'" />

  <Button v-else-if="node.type === 'Button'" :data-a2ui-id="node.componentId" type="button" class="self-start"
    :variant="p.variant === 'primary' ? 'default' : p.variant === 'borderless' ? 'ghost' : 'outline'" @click="action?.()">
    <A2uiNode v-if="child(p.child)" :node="child(p.child)!" />
  </Button>

  <div v-else-if="node.type === 'TextField'" :data-a2ui-id="node.componentId" class="grid min-w-0 gap-1.5">
    <label v-if="label" :for="id" class="text-sm font-medium">{{ label }}</label>
    <Textarea v-if="p.variant === 'longText'" :id="id" :model-value="String(field?.value ?? '')"
      :placeholder="String(bound(p.placeholder, ''))" @update:model-value="field?.set?.(String($event))" />
    <Input v-else :id="id" :type="p.variant === 'number' ? 'number' : p.variant === 'obscured' ? 'password' : 'text'"
      :model-value="String(field?.value ?? '')" :placeholder="String(bound(p.placeholder, ''))"
      @update:model-value="field?.set?.(String($event))" />
  </div>

  <label v-else-if="node.type === 'CheckBox'" :data-a2ui-id="node.componentId" class="flex items-center gap-2 text-sm">
    <input type="checkbox" class="size-4 accent-primary" :checked="!!field?.value" @change="field?.set?.(($event.target as HTMLInputElement).checked)" />
    <span>{{ label }}</span>
  </label>

  <div v-else-if="node.type === 'Slider'" :data-a2ui-id="node.componentId" class="grid gap-1.5">
    <label :for="id" class="flex justify-between text-sm font-medium">
      <span>{{ label }}</span><span class="tabular-nums text-muted-foreground">{{ field?.value }}</span>
    </label>
    <input :id="id" type="range" class="w-full accent-primary" :min="Number(p.min ?? 0)" :max="Number(p.max ?? 100)"
      :step="p.steps ? (Number(p.max ?? 100) - Number(p.min ?? 0)) / Number(p.steps) : 1"
      :value="Number(field?.value ?? 0)" @input="field?.set?.(Number(($event.target as HTMLInputElement).value))" />
  </div>

  <fieldset v-else-if="node.type === 'ChoicePicker'" :data-a2ui-id="node.componentId" class="grid gap-1.5">
    <legend v-if="label" class="text-sm font-medium">{{ label }}</legend>
    <div class="flex flex-wrap gap-2" :class="p.displayStyle === 'chips' ? '' : 'flex-col'">
      <template v-for="option in options" :key="option.value">
        <Button v-if="p.displayStyle === 'chips'" type="button" size="sm" :variant="selected.includes(option.value) ? 'default' : 'outline'"
          :aria-pressed="selected.includes(option.value)" @click="pick(option.value)">{{ option.label.value }}</Button>
        <label v-else class="flex items-center gap-2 text-sm">
          <input :type="single ? 'radio' : 'checkbox'" :name="id" class="size-4 accent-primary" :checked="selected.includes(option.value)"
            @change="pick(option.value)" />
          <span>{{ option.label.value }}</span>
        </label>
      </template>
    </div>
  </fieldset>
</template>
