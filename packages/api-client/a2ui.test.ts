import { test } from "node:test";
import assert from "node:assert/strict";
import { NodeResolver, peekValue } from "@a2ui/web_core";
import { createA2uiSession, type A2uiAction, type A2uiMessage } from "./a2ui";
import { a2uiMessages, a2uiTurns } from "./a2ui-gallery";
import type { Run } from "./index";

const catalogId = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json";
const form = [
  { id: "root", component: "Card", child: "layout" },
  { id: "layout", component: "Column", children: ["name_field", "submit", "greeting"] },
  { id: "name_field", component: "TextField", label: "Your name", value: { "@path": "/teammate/name" } },
  { id: "submit_label", component: "Text", text: "Say hello" },
  { id: "submit", component: "Button", child: "submit_label", variant: "primary",
    action: { event: { name: "submit", context: { name: { "@path": "/teammate/name" } } } } },
  { id: "greeting", component: "Text", text: { "@path": "/greeting" } },
];
const shown: A2uiMessage[] = [
  { version: "1.0", createSurface: { surfaceId: "welcome", catalogId } },
  { version: "1.0", updateComponents: { surfaceId: "welcome", components: form } },
  { version: "1.0", updateDataModel: { surfaceId: "welcome", path: "/", value: { teammate: { name: "" }, greeting: "" } } },
];
const answered: A2uiMessage[] = [
  { version: "1.0", updateDataModel: { surfaceId: "welcome", path: "/teammate/name", value: "Ada" } },
  { version: "1.0", updateDataModel: { surfaceId: "welcome", path: "/greeting", value: "Welcome aboard, Ada!" } },
];

function run(tools: string[], results: string[]) {
  return { id: "r", thread_id: "t", kind: "chat", prompt: "", status: "completed", output: "", tools, tool_results: results } as unknown as Run;
}

test("surface tool results become messages in order, and nothing else does", () => {
  const items = [
    run(["count_words", "render_surface"], ["3", JSON.stringify(shown)]),
    run(["update_surface_data"], [JSON.stringify(answered)]),
    run(["render_surface"], ["Invalid A2UI, nothing was shown: Unknown component Chart"]),
    run(["render_surface"], ['{"version":"1.0"}']),
  ];
  assert.deepEqual(a2uiMessages(items), [...shown, ...answered]);
  assert.deepEqual(a2uiMessages([run(["render_surface"], [])]), []);
  assert.equal(a2uiTurns.length, new Set(a2uiTurns.map(turn => turn.id)).size);
});

test("a growing list is applied as a delta and a shorter one rebuilds the surfaces", () => {
  const actions: A2uiAction[] = [];
  const session = createA2uiSession(action => actions.push(action));
  let changes = 0;
  session.onChange(() => { changes += 1; });

  session.apply(shown);
  const [first] = session.surfaces();
  assert.equal(first.id, "welcome");
  assert.equal(session.generation, 0);

  session.apply([...shown, ...answered]);
  assert.equal(session.surfaces()[0], first);
  assert.equal(session.generation, 0);
  assert.equal(first.dataModel.get("/greeting"), "Welcome aboard, Ada!");

  session.apply([...shown, ...answered]);
  assert.equal(changes, 2);

  session.apply(shown);
  assert.equal(session.generation, 1);
  assert.notEqual(session.surfaces()[0], first);
  assert.equal(session.surfaces()[0].dataModel.get("/greeting"), "");
  assert.deepEqual(session.errors, []);
  assert.deepEqual(actions, []);
  session.dispose();
});

test("a button resolves its bindings before the action leaves the renderer", () => {
  const actions: A2uiAction[] = [];
  const session = createA2uiSession(action => actions.push(action));
  session.apply(shown);
  const resolver = new NodeResolver(session.surfaces()[0]);
  const layout = peekValue(peekValue(resolver.rootNode)!.props).child as { props: never };
  const children = (peekValue(layout.props) as { children: { componentId: string; props: never }[] }).children;
  const field = peekValue(children.find(node => node.componentId === "name_field")!.props) as { value: { set(value: string): void } };
  const button = peekValue(children.find(node => node.componentId === "submit")!.props) as { action(): void };
  field.value.set("Ada");
  button.action();
  assert.equal(actions.length, 1);
  assert.deepEqual(
    { name: actions[0].name, surfaceId: actions[0].surfaceId, sourceComponentId: actions[0].sourceComponentId, context: actions[0].context },
    { name: "submit", surfaceId: "welcome", sourceComponentId: "submit", context: { name: "Ada" } },
  );
  resolver.dispose();
  session.dispose();
});

test("a surface that the catalog rejects is reported and not shown", () => {
  const session = createA2uiSession(() => {});
  session.apply([
    shown[0],
    { version: "1.0", updateComponents: { surfaceId: "welcome", components: [{ id: "root", component: "Chart" }] } },
  ]);
  const root = peekValue(new NodeResolver(session.surfaces()[0]).rootNode);
  assert.equal(root?.state, "unknown-type");
  session.dispose();
});
