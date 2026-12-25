import type { createClient, Run } from "./index";
import { createGalleryPlayback, type GalleryPlaybackOptions, type GalleryPlaybackState } from "./gallery-playback";

// The prompts are what a model or a renderer would send. The offline model answers each with a real
// tool call, so the surfaces below come from run events and not from a script in the browser.
export const a2uiTurns = [
  { id: "a2ui.form", title: "Show a form", prompt: "Ask the new teammate for their name." },
  { id: "a2ui.action", title: "Answer the action", prompt: 'A2UI action submit on surface welcome: {"name": "Ada"}' },
  { id: "a2ui.invalid", title: "Reject an invalid surface", prompt: "Show a chart of last week's builds." },
] as const;

export const a2uiPlayback: GalleryPlaybackOptions = { key: "workbench.gallery.a2ui.v1", scenarios: a2uiTurns, surfaces: true };

export const a2uiSources = [
  "packages/api-client/a2ui-gallery.ts",
  "packages/api-client/a2ui.ts",
  "apps/ui/next/app/gallery/a2ui-gallery.tsx",
  "apps/ui/vue/src/components/agent/A2uiGallery.vue",
  "apps/ui/vue/src/components/agent/A2uiNode.vue",
  "core/src/agent_workbench_core/a2ui.py",
  "core/src/agent_workbench_core/fake_llm.py",
];

const surfaceTools = new Set(["render_surface", "update_surface_data"]);

export type A2uiRunMessage = { version: "1.0" } & Record<string, unknown>;

function isMessage(value: unknown): value is A2uiRunMessage {
  return typeof value === "object" && value !== null && (value as { version?: unknown }).version === "1.0";
}

// The A2UI messages that surface tools returned in these runs, in order. A rejected surface has none.
export function a2uiMessages(items: readonly Run[]): A2uiRunMessage[] {
  return items.flatMap(run => run.tools.flatMap((name, index) => {
    if (!surfaceTools.has(name)) return [];
    try {
      const data: unknown = JSON.parse(run.tool_results?.[index] ?? "");
      return Array.isArray(data) ? data.filter(isMessage) : [];
    } catch {
      return [];
    }
  }));
}

export function a2uiState(items: readonly Run[], actions: readonly unknown[]) {
  const run = items.at(-1);
  return JSON.stringify({
    thread_id: run?.thread_id, run_id: run?.id, status: run?.status ?? "idle",
    revision: run?.revision, tools: run?.tools, messages: a2uiMessages(items), actions,
  }, null, 2);
}

export function createA2uiPlayback(connection: string | ReturnType<typeof createClient>,
  publish: (state: GalleryPlaybackState) => void, navigate?: (step: number) => void, initial?: number) {
  return createGalleryPlayback(connection, publish, navigate, initial, a2uiPlayback);
}
