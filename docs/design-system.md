# Agent Orbit design blueprint

The visual identity pairs an editorial serif question with an orbit of fine burgundy lines. The orbit marks a fresh conversation. During execution the graph takes its place and carries the visual emphasis.

## Layout

```text
Brand             │ Sidebar toggle   Deep Agents             Shortcuts
New session       │
                  │                    Orbit
Deep Agents       │             What are we working on?
Workflow          │           ┌────────────────────────────┐
Gallery           │           │ Message                    │
Recent sessions   │           │ Model · Mode           ↑   │
Observability     │           └────────────────────────────┘
Settings          │                Prompt suggestions
```

- Desktop uses a 248px collapsible rail. Keep the empty composer and prompt suggestions together in a centered column up to 48rem wide. Suggestions populate the editor for review. Submission moves the composer to the bottom and preserves a separate scrolling conversation.
- At 760px and below, fold navigation behind the header toggle. Keep navigation, run lookup and input usable with touch and a short viewport.
- The workflow canvas uses a lightly dotted surface. Keep graph controls, orientation, node inspection and approval actions visible. In Gallery, keep the scenario counter, transport, recording controls and list together across both frameworks.

## Tokens and hierarchy

| Element | Specification |
| --- | --- |
| Canvas, card, rail | Warm background, white surfaces, deep plum navigation |
| Primary and focus | Existing shadcn primary and ring, mixed with transparency for shadows |
| Type | System sans for controls and messages, Georgia or platform serif for display, monospace for IDs |
| Rhythm | 4px base, 8px control gaps, 16px panels, 24 to 32px section spacing |
| Lines | 1px boundaries, 1.6px icons and connectors, 2px keyboard focus |
| Shape | 10px controls, 14px cards, 20px composer, round status markers |

## Interaction and motion

Use the shared stylesheet to animate tabs, selected titles, messages, sheets, menus, DAG layout changes and disclosures. Keep content mounted during stream updates. Use 150ms exits, 210–230ms reveals and a 260ms sheet entrance. Native details use intrinsic height transitions where supported and a short entrance otherwise. Disable decorative motion when the system requests reduced motion.


- Keep the send action primary. Enter submits, Shift+Enter inserts a line, and composition events remain with the IME. Show keyboard help on request.
- Use 160ms for hover and focus, 260ms for a single entrance, and a soft 1.8s pulse on running markers. Keep all motion optional under reduced motion preferences.
- Pending uses a neutral outline. Running adds a burgundy glow. Waiting uses amber, completion uses green, failure or rejection uses destructive, and skipped uses dashed boundaries. Pair color with text and icons.
- Preserve the current shadcn components and semantic tokens. Put product styling in packages/design-tokens/theme.css and interaction data in workspace.ts. Use owned classes and accessible states. Keep generated component sources and package versions independently patchable.

## Review checklist

Check both web renderers at desktop and phone widths. Test prompt suggestions, keyboard focus, run lookup, approval and results, saved Gallery playback, narrow navigation and reduced motion. Confirm that only real runtime events advance execution status.

## Model and workflow feedback

Keep the active provider visible in the composer. Connect accounts in a shadcn Settings Sheet with an empty password field or device login. Search their catalogs in the composer popover. A provider change starts a fresh conversation. A review node uses the same running glow as a tool node. The progress bar counts completed tasks from the event stream. The assistant displays the model's review or progress update alongside the execution record.

The design draws on [LibreChat user-provided credentials](https://www.librechat.ai/docs/quick_start/custom_endpoints) and [Langflow component inspection](https://docs.langflow.org/logging).

## Personal workspace

The primary action is to send a prompt with a known execution mode. Keep the orbital mark as the signature. Use paper #fcfaf8, ink #291f24, plum #301c2b, berry #680c2c and blush #efe4e8. Use Charter for the opening question, system sans for controls and monospace for trace IDs. Use 16px body text and 12px metadata. Keep the active rail row tonal with no edge stripe. Allow 320ms for a decelerating rail transition and remove it for reduced motion.

```text
New session     | Runtime                            Shortcuts
Modes           |              Orbit
Gallery         |              Question
Recent sessions |      [ Message                       ]
                |      [ Model v  Simulation       Send ]
Observability   |          Example actions
Settings        |
```

Keep credentials in Settings and model selection inside the shadcn Input Group. Mark simulation before submission. Distinguish language generation from deterministic workflow execution. Session rows reopen the thread. Expose technical IDs, durations and feedback synchronization in Observability. Component copy uses a shared English and Korean catalog with per-surface overrides.
