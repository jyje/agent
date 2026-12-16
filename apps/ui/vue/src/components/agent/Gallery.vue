<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { GitBranchIcon, SparklesIcon } from "@lucide/vue";
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from "reka-ui";
import { galleryRoute, pushGalleryRoute } from "@workbench/design-tokens/workflow";
import LiveChatGallery from "./LiveChatGallery.vue";
import WorkflowGallery from "./WorkflowGallery.vue";

const route = ref(galleryRoute(new URL(location.href)));
const tabClass = "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground focus-visible:outline-2 focus-visible:outline-ring data-[state=active]:bg-card data-[state=active]:text-foreground data-[state=active]:shadow-sm";

function sync() { route.value = galleryRoute(new URL(location.href)); }
function navigate(tab: string, index?: number) {
  route.value = pushGalleryRoute(tab, index);
}

onMounted(() => {
  window.addEventListener("hashchange", sync);
  window.addEventListener("popstate", sync);
});
onUnmounted(() => {
  window.removeEventListener("hashchange", sync);
  window.removeEventListener("popstate", sync);
});

</script>

<template>
  <div class="workbench-gallery mx-auto max-w-7xl px-4 py-7 sm:px-8 sm:py-10">
    <h2 class="workbench-heading">Gallery</h2>
    <p class="mt-3 text-sm text-muted-foreground">Try conversation, tools, and workflow scenarios from the workbench.</p>
    <TabsRoot :model-value="route.tab" class="mt-7" @update:model-value="value => navigate(String(value))">
      <div class="border-b border-border pb-3">
        <TabsList aria-label="Agent surfaces" class="inline-flex gap-1 rounded-lg bg-muted p-1">
          <TabsTrigger :class="tabClass" value="chat"><SparklesIcon class="size-4" /> Agent</TabsTrigger>
          <TabsTrigger :class="tabClass" value="pipeline"><GitBranchIcon class="size-4" /> Workflow (To Do List)</TabsTrigger>
        </TabsList>
      </div>

      <TabsContent value="pipeline" force-mount class="data-[state=inactive]:hidden">
        <WorkflowGallery :id="route.id" :active="route.tab === 'pipeline'" @select="navigate('pipeline', $event)" />
      </TabsContent>

      <TabsContent value="chat" force-mount class="data-[state=inactive]:hidden">
        <LiveChatGallery :step="route.step" @select="navigate('chat', $event)" :active="route.tab === 'chat'" />
      </TabsContent>
    </TabsRoot>
  </div>
</template>
