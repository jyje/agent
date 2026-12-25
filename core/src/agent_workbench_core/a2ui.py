"""Agent tools that show A2UI v1.0 surfaces.

A tool returns the protocol messages as JSON text, so a run records them like any other tool result.
A renderer applies them. Nothing is sent before the basic catalog accepts the messages on top of the
surfaces that the conversation already shows.
"""

import json
from collections.abc import Awaitable, Callable, Iterable
from typing import Annotated, Any

from a2ui.core import (
    STRICT_VALIDATION,
    A2uiError,
    MessageProcessor,
    MessageProcessorOptions,
)
from a2ui.core.basic_catalog.v1_0 import BasicCatalog
from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import BaseMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.config import get_config
from langgraph.prebuilt import InjectedState

CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
INVALID_PREFIX = "Invalid A2UI, nothing was shown:"
SURFACE_TOOLS = ("render_surface", "update_surface_data")
# A client that draws surfaces sets this key in the run's `configurable`.
SURFACES_KEY = "surfaces"
SURFACE_PROMPT = (
    "To show the user a form or other interface, call render_surface with a flat A2UI v1.0 basic catalog "
    "component list that includes the id root, and call update_surface_data to change a shown surface. "
    "If either tool reports an error, explain it and do not claim that anything was shown or changed."
)


def a2ui_message(kind: str, **body: Any) -> dict[str, Any]:
    return {"version": "1.0", kind: body}


def validate_messages(messages: list[dict[str, Any]]) -> None:
    """Check messages the way a strict renderer would, without showing anything."""
    MessageProcessor(
        [BasicCatalog()], options=MessageProcessorOptions(validation_config=STRICT_VALIDATION),
    ).process_messages(messages)


def surface_messages(text: str) -> list[dict[str, Any]]:
    """The A2UI messages in a surface tool's result, or none for anything else (such as an error)."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def shown_messages(history: Iterable[BaseMessage]) -> list[dict[str, Any]]:
    """The A2UI messages that surface tools returned in a conversation. A rejected call returned none."""
    return [
        item for message in history if message.type == "tool" and message.name in SURFACE_TOOLS
        for item in surface_messages(message.text)
    ]


def _checked(shown: list[dict[str, Any]], messages: list[dict[str, Any]]) -> str:
    try:
        validate_messages([*shown, *messages])
    except A2uiError as error:
        return f"{INVALID_PREFIX} {error}"
    return json.dumps(messages)


@tool
def render_surface(
    surface_id: str,
    components: list[dict[str, Any]],
    history: Annotated[list[Any], InjectedState("messages")],
    data: dict[str, Any] | None = None,
) -> str:
    """Show a UI surface to the user. `components` is a flat A2UI v1.0 basic catalog list that includes id "root".

    A surface with the same id is replaced.
    """
    shown = shown_messages(history)
    messages = [
        a2ui_message("createSurface", surfaceId=surface_id, catalogId=CATALOG_ID),
        a2ui_message("updateComponents", surfaceId=surface_id, components=components),
    ]
    if any(item.get("createSurface", {}).get("surfaceId") == surface_id for item in shown):
        messages.insert(0, a2ui_message("deleteSurface", surfaceId=surface_id))
    if data is not None:
        messages.append(a2ui_message("updateDataModel", surfaceId=surface_id, path="/", value=data))
    return _checked(shown, messages)


@tool
def update_surface_data(
    surface_id: str,
    values: dict[str, Any],
    history: Annotated[list[Any], InjectedState("messages")],
) -> str:
    """Change values in a shown surface. `values` maps JSON pointers such as "/greeting" to new values."""
    if not values:
        return f"{INVALID_PREFIX} values is empty."
    return _checked(shown_messages(history), [
        a2ui_message("updateDataModel", surfaceId=surface_id, path=path, value=value)
        for path, value in values.items()
    ])


A2UI_TOOLS = [render_surface, update_surface_data]


class SurfaceMiddleware(AgentMiddleware):
    """Offer the surface tools only in runs whose client draws surfaces.

    Other clients would show the messages as a plain tool result while the agent says that a form is on screen.
    """

    tools = A2UI_TOOLS

    @staticmethod
    def _offer(request: ModelRequest) -> ModelRequest:
        if get_config().get("configurable", {}).get(SURFACES_KEY):
            system = request.system_message
            return request.override(system_message=SystemMessage(content=[
                *(system.content_blocks if system else []),
                {"type": "text", "text": f"\n\n{SURFACE_PROMPT}"},
            ]))
        return request.override(tools=[
            item for item in request.tools
            if (item.get("name") if isinstance(item, dict) else item.name) not in SURFACE_TOOLS
        ])

    def wrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], ModelResponse]):
        return handler(self._offer(request))

    async def awrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]):
        return await handler(self._offer(request))
