<script setup lang="ts">
import { onUnmounted } from "vue";
import { NodeResolver, type SurfaceModel } from "@a2ui/web_core";
import A2uiNode from "./A2uiNode.vue";
import { useRoot } from "./a2ui";

// A surface is a flat list of components. The resolver turns it into a tree with its bindings and actions
// already bound, and keeps it current as messages arrive.
const props = defineProps<{ surface: SurfaceModel }>();
const resolver = new NodeResolver(props.surface);
const root = useRoot(() => resolver.rootNode);
onUnmounted(() => resolver.dispose());
</script>

<template>
  <div :data-a2ui-surface="surface.id" class="min-w-0">
    <A2uiNode v-if="root" :node="root" />
  </div>
</template>
