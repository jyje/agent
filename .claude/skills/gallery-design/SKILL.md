---
name: gallery-design
description: Review or build Gallery tabs and executable scenarios in jyje/agent. Use for Gallery layout, scenario controls, playback, real runtime events, and recording across Next.js and Vue.
---

# Gallery design

Inspect the current Gallery in Next.js and Vue before changing one of them. Apply the same design to existing and new tabs.

## Layout and controls

- Use the existing shadcn components and workspace styles. Use a scenario sidebar and a preview side by side on wide screens. On narrow screens, place the scenario list and its controls above the preview.
- Put the live counter in the heading, as in `Scenarios (1/3)`. Under the heading, place the previous arrow, Play or Pause button, and next arrow in that order. Use icon buttons labelled `Previous scenario` and `Next scenario`, and disable the appropriate arrow at either end. Put the recording status under the controls. Highlight the selected scenario.
- Include a `New session` button and a `Saved recordings` disclosure in the shared controls. Starting a new session archives the current recording, creates fresh run or thread IDs, and plays only the first scenario. Opening an archived recording restores its playback position in a paused state.
- Keep domain actions in the preview. A Workflow preview can export OTLP, change DAG orientation, and inspect nodes. These actions are separate from the shared playback controls.
- Use the shared playback controls in `apps/ui/next/app/gallery/scenario-controls.tsx` and `apps/ui/vue/src/components/agent/ScenarioControls.vue`. Reuse the API client controllers for equivalent execution and recording behavior.
- Pass the scenario list to `ScenarioControls`. Keep the counter, recording actions and selection buttons together. Give each scenario a stable ID. Use `ScenarioDetails` beneath both previews for the ID, expandable Agent state and Source paths.
- Use the shared gallery route helpers. Numbered links use `?tab=chat#2` or `?tab=workflow#2`. Bare `#2` remains a Workflow link. Switching tabs pauses the hidden player and preserves its position.
- Use the shared motion rules in `packages/design-tokens/theme.css`. Key only the changing title, preserve the DAG viewport and message list, and honor reduced motion. Verify that opening details does not reset a replay.

## Playback

- Treat the scenarios of a tab as one conversation that is replayed. Order them so that each prompt follows from the ones before it, and show that conversation in every tab, including Workflow.
- Open a selected scenario like a link to its place in the conversation: its question near the top, the earlier messages above it, and its recorded reply below. Use `RunConversation` with `replay` in Next.js and `GalleryConversation` in Vue. Hold that place while images and code load, and let go when the reader scrolls. During Play, each new question moves to the top and the view then follows the reply.
- Start paused. With Auto-play on, a list click or an arrow plays from that scenario to the end. With it off, both only move there and Play plays that scenario. Direct links always open paused. Pause freezes presentation and stops new submissions.
- Execute missing prerequisite steps with real inputs before a selected step. Display actual server events. Keep stable run and thread identifiers, deduplicate submissions and events, and preserve separate executions for mutually exclusive branches.
- Automatically save received snapshots and the playback position in the browser. After reload, reuse recorded events for replay and reconnect to an unfinished run when it remains available on the server.
- For agent conversations, show the steps that motivate a state change. For example, review the input and propose a plan before invoking the tool that creates the to-do list. Display actual tool output and provide an `Agent state` disclosure below the conversation using the current playback snapshot.

## Tests tab

Run the Tests tab in both apps after changing how messages are drawn. When a feature changes what the user sees, add a scenario with its checks to `packages/api-client/gallery-tests.ts` and a fixed reply to `RENDER_REPLIES` in `core/src/agent_workbench_core/fake_llm.py`. Prove that a new check works by breaking the feature once. Test runs send `X-Agent-Workspace: tests`, which keeps them out of the user's sessions, observability and exported traces.

## Verification

Exercise the same interactions on Next.js and Vue in the browser, including the initial paused screen, list click, arrows, continuous Play, reload, a new session that uses a different run or thread ID, and reopening the archived recording. Verify requests and state changes with a real run. For layout changes, check both stacked and side-by-side views. Use the project's local web preview unless the user asks for a different surface.
