<script setup lang="ts">
import { executedTasks, workflowApprovalText, type Run } from "@workbench/api-client";
import type { GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { Button } from "@/components/ui/button";
import { Message, MessageContent } from "@/components/ui/message";
import { MessageScroller, MessageScrollerButton, MessageScrollerContent, MessageScrollerItem, MessageScrollerProvider, MessageScrollerViewport } from "@/components/ui/message-scroller";
import MessageResponse from "./MessageResponse.vue";
import ReasoningBlock from "./ReasoningBlock.vue";
import ReplayPosition from "./ReplayPosition.vue";
import ToolTrace from "./ToolTrace.vue";
import { useCopy } from "./copy";

// The conversation opens at the selected scenario's question, and each new question moves to the top.
defineProps<{ state: Pick<GalleryPlaybackState, "items" | "current" | "playing" | "seek"> }>();
defineSlots<{ footer?(props: { run: Run }): unknown }>();
const t = useCopy();
</script>

<template>
  <MessageScrollerProvider :key="state.seek" auto-scroll>
    <MessageScroller>
      <MessageScrollerViewport>
        <MessageScrollerContent aria-label="Conversation" class="gap-5 p-5">
          <template v-for="run in state.items" :key="run.id">
            <MessageScrollerItem :message-id="`${run.id}-user`" scroll-anchor>
              <Message align="end"><MessageContent>
                <Bubble align="end" variant="muted"><BubbleContent>{{ run.prompt }}</BubbleContent></Bubble>
              </MessageContent></Message>
            </MessageScrollerItem>
            <MessageScrollerItem :message-id="`${run.id}-assistant`">
              <Message><MessageContent class="gap-3">
                <ReasoningBlock v-if="run.reasoning || run.reasoning_active" :reasoning="run.reasoning"
                  :streaming="!!run.reasoning_active && run.status === 'running'"
                  :duration-ms="run.reasoning_duration_ms" :t="t" />
                <ToolTrace v-if="run.tools.length" :tools="run.tools" :results="run.tool_results" />
                <MessageResponse v-if="run.output && run.kind === 'chat'" :text="run.output" :streaming="run.status === 'running'" />
                <p v-else-if="run.output" class="workbench-result whitespace-pre-wrap break-words">{{ run.output }}</p>
                <ToolTrace v-if="executedTasks(run).tools.length" :prefix="t.tools" v-bind="executedTasks(run)" />
                <section v-if="run.status === 'waiting'" class="workbench-approval" aria-label="Approval requested">
                  <h3 class="text-sm font-semibold">{{ run.workflow_execution ? t.reviewPlan : t.draft }}</h3>
                  <p class="whitespace-pre-wrap break-words">{{ workflowApprovalText(run) }}</p>
                  <div class="flex gap-2">
                    <Button size="sm" disabled>{{ t.approve }}</Button>
                    <Button size="sm" variant="outline" disabled>{{ t.reject }}</Button>
                  </div>
                </section>
                <slot name="footer" :run="run" />
              </MessageContent></Message>
            </MessageScrollerItem>
          </template>
        </MessageScrollerContent>
      </MessageScrollerViewport>
      <MessageScrollerButton />
    </MessageScroller>
    <ReplayPosition :message-id="!state.playing && state.current ? `${state.current.id}-user` : undefined" />
  </MessageScrollerProvider>
</template>
