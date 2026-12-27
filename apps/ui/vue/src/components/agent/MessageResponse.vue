<script lang="ts">
import { h, type FunctionalComponent } from "vue";
import type { NodeTransform } from "@comark/vue";
import { videoPermissions, youtubeEmbed } from "@workbench/api-client/embeds";
import html from "@comark/vue/plugins/html";
import linkify from "@comark/vue/plugins/linkify";
import security from "@comark/vue/plugins/security";
import taskList from "@comark/vue/plugins/task-list";
import MarkdownCodeBlock from "./MarkdownCodeBlock.vue";

// Replies are untrusted. Comark's own syntax can create any element, such as :iframe{src="..."},
// so only standard Markdown is parsed and only these tags are rendered.
const allowedTags = [
  "p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6", "strong", "em", "del", "b", "i", "s", "sub", "sup", "kbd",
  "code", "pre", "blockquote", "ul", "ol", "li", "a", "img", "table", "thead", "tbody", "tr", "th", "td", "input",
  // transformNode draws only YouTube frames.
  "iframe",
];
const options = { registerDefaultPlugins: false, headingIds: false } as const;
const plugins = [html(), linkify(), taskList(), security({ allowedTags })];

// Links open outside the app. Raw HTML keeps its tag but not its style or class.
const transformNode: NodeTransform = ({ tag, props, node }) => {
  // ![title](YouTube address) and a pasted YouTube iframe both become the player.
  if (tag === "img" || tag === "iframe") {
    const video = youtubeEmbed(props.src);
    if (video) return { tag: "iframe", props: { ...videoPermissions, src: video, title: props.title || props.alt || "YouTube video" } };
    if (tag === "iframe") return { tag: "span", props: {} };
  }
  const html = (node[1] as { $?: { html?: number } }).$?.html;
  if (!html && tag !== "a") return;
  const next = { ...props };
  if (html) { delete next.style; delete next.class; }
  if (tag === "a") Object.assign(next, { target: "_blank", rel: "noopener noreferrer" });
  return { props: next };
};

const MarkdownTable: FunctionalComponent = (_, { slots }) =>
  h("div", { class: "typeset-scroll" }, [h("table", slots.default?.())]);
const components = { pre: MarkdownCodeBlock, table: MarkdownTable };
</script>

<script setup lang="ts">
import { computed, provide } from "vue";
import { Markdown } from "@comark/vue";

// The shadcn-vue Code Block pattern: Comark renders the Markdown and Code Block renders fenced code.
const props = defineProps<{ text: string; streaming?: boolean }>();

// The code of the last fence while it is still open.
const openFence = computed(() => {
  const lines = props.text.trim().split("\n");
  const fences = lines.flatMap((line, index) => (line.startsWith("```") ? [index] : []));
  return props.streaming && fences.length % 2 ? lines.slice(fences.at(-1)! + 1).join("\n") : null;
});
provide("markdown-open-fence", openFence);
</script>

<template>
  <!-- Comark parses in an async setup, which Vue renders only inside Suspense. -->
  <Suspense>
    <Markdown class="typeset typeset-chat" :value="text" :streaming="streaming" :options="options" :plugins="plugins"
      :components="components" :transform-node="transformNode" />
  </Suspense>
</template>
