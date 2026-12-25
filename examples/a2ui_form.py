"""Let an offline agent describe a form as A2UI v1.0 messages, then answer the user's action."""

import argparse
import json
from typing import Any

from a2ui.core import (
    STRICT_VALIDATION,
    A2uiError,
    MessageProcessor,
    MessageProcessorOptions,
)
from a2ui.core.basic_catalog.v1_0 import BasicCatalog
from agent_workbench_core import FakeLLM, FakeRule
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool

CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"

# What a model would write. A surface is a flat list of components that refer to each other by id.
# Text and inputs read the data model through {"@path": ...}. The button sends an action event.
WELCOME_FORM = [
    {"id": "root", "component": "Card", "child": "layout"},
    {"id": "layout", "component": "Column", "children": ["title", "name_field", "submit", "greeting"]},
    {"id": "title", "component": "Text", "text": "Welcome to the team"},
    {"id": "name_field", "component": "TextField", "label": "Your name", "value": {"@path": "/teammate/name"}},
    {"id": "submit_label", "component": "Text", "text": "Say hello"},
    {"id": "submit", "component": "Button", "child": "submit_label", "variant": "primary",
     "action": {"event": {"name": "submit", "context": {"name": {"@path": "/teammate/name"}}}}},
    {"id": "greeting", "component": "Text", "text": {"@path": "/greeting"}},
]

RULES = (
    FakeRule(r"^Ask the new teammate for their name\.$", tool="render_surface", arguments=json.dumps({
        "surface_id": "welcome",
        "components": WELCOME_FORM,
        "data": {"teammate": {"name": ""}, "greeting": ""},
    })),
    FakeRule(r"^A2UI action submit on surface (\w+): \{\"name\": \"(.+)\"\}$", tool="set_value", arguments=json.dumps({
        "surface_id": "{1}", "path": "/greeting", "value": "Welcome aboard, {2}!",
    })),
    FakeRule(r"^Surface (\w+) is ready\.", "The {1} form is on screen. I am waiting for a name.", role="tool"),
    FakeRule(r"^Updated (\S+) on (\w+)\.", "I greeted the teammate on the {2} form.", role="tool"),
)


def validator() -> MessageProcessor:
    """Check messages the way a strict renderer would, without showing anything."""
    return MessageProcessor(
        [BasicCatalog()], options=MessageProcessorOptions(validation_config=STRICT_VALIDATION),
    )


def message(kind: str, **body: Any) -> dict[str, Any]:
    return {"version": "1.0", kind: body}


def make_tools(outbox: list[dict[str, Any]]):
    """Agent tools. Whatever they accept is queued in `outbox` for the renderer."""

    @tool
    def render_surface(surface_id: str, components: list[dict], data: dict | None = None) -> str:
        """Show a UI surface. `components` is a flat A2UI v1.0 basic catalog list that includes id "root"."""
        messages = [
            message("createSurface", surfaceId=surface_id, catalogId=CATALOG_ID),
            message("updateComponents", surfaceId=surface_id, components=components),
        ]
        if data is not None:
            messages.append(message("updateDataModel", surfaceId=surface_id, path="/", value=data))
        try:
            validator().process_messages(messages)
        except A2uiError as error:
            return f"Invalid A2UI, nothing was shown: {error}"
        outbox.extend(messages)
        return f"Surface {surface_id} is ready."

    @tool
    def set_value(surface_id: str, path: str, value: str) -> str:
        """Change one value in a surface's data model. Components bound to the path update on their own."""
        outbox.append(message("updateDataModel", surfaceId=surface_id, path=path, value=value))
        return f"Updated {path} on {surface_id}."

    return [render_surface, set_value]


class Renderer:
    """A renderer without a screen. A browser would draw the same surface and report the same action."""

    def __init__(self) -> None:
        self.actions: list[dict[str, Any]] = []
        self.processor = MessageProcessor(
            [BasicCatalog()], action_handler=self.actions.append,
            options=MessageProcessorOptions(validation_config=STRICT_VALIDATION),
        )

    def receive(self, messages: list[dict[str, Any]]) -> None:
        self.processor.process_messages(messages)

    def surface(self, surface_id: str):
        found = self.processor.model.get_surface(surface_id)
        if found is None:
            raise KeyError(f"No surface named {surface_id}")
        return found

    def value(self, surface_id: str, path: str) -> Any:
        return self.surface(surface_id).data_model.get(path)

    def type_into(self, surface_id: str, path: str, text: str) -> None:
        self.surface(surface_id).data_model.set(path, text)

    def click(self, surface_id: str, component_id: str) -> None:
        surface = self.surface(surface_id)
        component = surface.components_model.get(component_id)
        if component is None:
            raise KeyError(f"No component named {component_id}")
        action = component.properties["action"]
        context = {
            key: surface.data_model.get(value["@path"]) if isinstance(value, dict) and "@path" in value else value
            for key, value in action["event"].get("context", {}).items()
        }
        # Bindings are resolved before the action leaves the renderer.
        surface.dispatch_action({"event": {**action["event"], "context": context}}, component_id)


def run() -> dict[str, Any]:
    """Play one round trip. The agent shows a form, the user answers, and the agent reacts."""
    outbox: list[dict[str, Any]] = []
    renderer = Renderer()
    trace: list[tuple[str, dict[str, Any]]] = []

    def deliver() -> None:
        messages, outbox[:] = list(outbox), []
        trace.extend(("agent -> renderer", item) for item in messages)
        renderer.receive(messages)

    agent = create_agent(FakeLLM(rules=RULES), tools=make_tools(outbox))
    history = agent.invoke({"messages": [HumanMessage("Ask the new teammate for their name.")]})["messages"]
    deliver()

    renderer.type_into("welcome", "/teammate/name", "Ada")
    renderer.click("welcome", "submit")
    action = renderer.actions[-1]
    trace.append(("renderer -> agent", {"version": "1.0", "action": action}))

    prompt = f"A2UI action {action['name']} on surface {action['surfaceId']}: {json.dumps(action['context'])}"
    history = agent.invoke({"messages": [*history, HumanMessage(prompt)]})["messages"]
    deliver()
    return {
        "trace": trace,
        "actions": renderer.actions,
        "greeting": renderer.value("welcome", "/greeting"),
        "reply": history[-1].text,
    }


def describe(message: dict[str, Any]) -> str:
    kind = next(key for key in message if key != "version")
    body = message[kind]
    detail = {
        "createSurface": lambda: body["surfaceId"],
        "updateComponents": lambda: f"{body['surfaceId']}: {len(body['components'])} components",
        "updateDataModel": lambda: f"{body['surfaceId']}: {body['path']} = {json.dumps(body['value'])}",
        "action": lambda: f"{body['name']} {json.dumps(body['context'])}",
    }[kind]()
    return f"{kind:<18}{detail}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wire", action="store_true", help="Print the A2UI messages as JSON lines")
    args = parser.parse_args()
    result = run()
    for direction, item in result["trace"]:
        print(json.dumps(item) if args.wire else f"{direction:<18}{describe(item)}")
    if not args.wire:
        print(f"greeting on screen: {result['greeting']}")
        print(f"agent said: {result['reply']}")


if __name__ == "__main__":
    main()
