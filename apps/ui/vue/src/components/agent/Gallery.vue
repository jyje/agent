<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { ArrowLeftIcon, GitBranchIcon, SparklesIcon } from "@lucide/vue";
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from "reka-ui";
import { workflowScenarioId, workflowScenarios, type WorkflowScenarioId } from "@workbench/design-tokens/workflow";
import { Button } from "@/components/ui/button";
import LiveChatGallery from "./LiveChatGallery.vue";
import WorkflowGallery from "./WorkflowGallery.vue";

const kind = ref("chat");
const dagId = ref<WorkflowScenarioId>(workflowScenarios[0].id);
const workbenchHref = /^\/gallery\/?$/.test(location.pathname) ? "/" : "./";
const tabClass = "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground focus-visible:outline-2 focus-visible:outline-ring data-[state=active]:bg-card data-[state=active]:text-foreground data-[state=active]:shadow-sm";

function sync() {
  const url = new URL(location.href);
  const scenario = url.searchParams.get("scenario");
  const numbered = /^#[1-9]\d*$/.test(url.hash) ? workflowScenarios[Number(url.hash.slice(1)) - 1] : undefined;
  if (numbered || scenario || url.hash === "#workflow-dag" || url.searchParams.get("tab") === "workflow" || url.searchParams.get("view") === "workflow-gallery") {
    kind.value = "pipeline";
    dagId.value = numbered?.id ?? workflowScenarioId(scenario);
  } else {
    kind.value = "chat";
  }
}

function navigate(tab: string, id?: WorkflowScenarioId) {
  const url = new URL(location.href);
  if (url.searchParams.get("view") === "workflow-gallery") url.searchParams.set("view", "gallery");
  url.searchParams.delete("scenario");
  url.searchParams.delete("tab");
  if (tab === "pipeline" && !id) url.searchParams.set("tab", "workflow");
  url.hash = id ? String(workflowScenarios.findIndex(item => item.id === id) + 1) : "";
  if (url.href !== location.href) history.pushState(null, "", url);
  sync();
}

sync();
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
  <header class="border-b border-border bg-card">
    <div class="mx-auto max-w-7xl px-4 py-3 sm:px-8">
      <Button as-child variant="ghost" size="sm"><a :href="workbenchHref"><ArrowLeftIcon /> Workbench</a></Button>
    </div>
  </header>
  <main class="workbench-gallery mx-auto max-w-7xl px-4 py-7 sm:px-8 sm:py-10">
    <h1 class="workbench-heading">Gallery</h1>
    <p class="mt-3 text-sm text-muted-foreground">Try conversation, tools, and workflow scenarios from the workbench.</p>
    <TabsRoot :model-value="kind" class="mt-7" @update:model-value="value => navigate(String(value))">
      <div class="border-b border-border pb-3">
        <TabsList aria-label="Agent surfaces" class="inline-flex gap-1 rounded-lg bg-muted p-1">
          <TabsTrigger :class="tabClass" value="chat"><SparklesIcon class="size-4" /> Deep Agents</TabsTrigger>
          <TabsTrigger :class="tabClass" value="pipeline"><GitBranchIcon class="size-4" /> Workflow</TabsTrigger>
        </TabsList>
      </div>

      <TabsContent value="pipeline" force-mount class="data-[state=inactive]:hidden">
        <WorkflowGallery :id="dagId" :active="kind === 'pipeline'" @select="navigate('pipeline', $event)" />
      </TabsContent>

      <TabsContent value="chat" force-mount class="data-[state=inactive]:hidden">
        <LiveChatGallery :active="kind === 'chat'" />
      </TabsContent>
    </TabsRoot>
  </main>
</template>
