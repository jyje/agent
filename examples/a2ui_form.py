"""Let an offline agent describe a form as A2UI v1.0 messages, then answer the user's action."""

import argparse
import json
from typing import Any

from a2ui.core import (
    STRICT_VALIDATION,
    MessageProcessor,
    MessageProcessorOptions,
)
from a2ui.core.basic_catalog.v1_0 import BasicCatalog
from agent_workbench_core import (
    A2UI_RULES,
    A2UI_TOOLS,
    SURFACE_TOOLS,
    FakeLLM,
    surface_messages,
)
from langchain.agents import create_agent
from langchain_core.messages import BaseMessage, HumanMessage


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


def shown_since(history: list[BaseMessage], start: int) -> list[dict[str, Any]]:
    """The A2UI messages that surface tools returned after `start`. A rejected surface returns none."""
    return [
        item for message in history[start:] if message.type == "tool" and message.name in SURFACE_TOOLS
        for item in surface_messages(message.text)
    ]


def run() -> dict[str, Any]:
    """Play one round trip. The agent shows a form, the user answers, and the agent reacts."""
    renderer = Renderer()
    trace: list[tuple[str, dict[str, Any]]] = []
    agent = create_agent(FakeLLM(rules=A2UI_RULES), tools=A2UI_TOOLS)

    history = agent.invoke({"messages": [HumanMessage("Ask the new teammate for their name.")]})["messages"]
    shown = shown_since(history, 0)
    trace.extend(("agent -> renderer", item) for item in shown)
    renderer.receive(shown)

    renderer.type_into("welcome", "/teammate/name", "Ada")
    renderer.click("welcome", "submit")
    action = renderer.actions[-1]
    trace.append(("renderer -> agent", {"version": "1.0", "action": action}))

    prompt = f"A2UI action {action['name']} on surface {action['surfaceId']}: {json.dumps(action['context'])}"
    seen = len(history)
    history = agent.invoke({"messages": [*history, HumanMessage(prompt)]})["messages"]
    shown = shown_since(history, seen)
    trace.extend(("agent -> renderer", item) for item in shown)
    renderer.receive(shown)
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
