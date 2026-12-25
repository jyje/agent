"""Agent tools that show A2UI v1.0 surfaces.

A tool returns the protocol messages as JSON text, so a run records them like any other tool result.
A renderer applies them. Nothing is sent before the basic catalog accepts the surface.
"""

import json
from typing import Any

from a2ui.core import (
    STRICT_VALIDATION,
    A2uiError,
    MessageProcessor,
    MessageProcessorOptions,
)
from a2ui.core.basic_catalog.v1_0 import BasicCatalog
from langchain_core.tools import tool

CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
INVALID_PREFIX = "Invalid A2UI, nothing was shown:"
SURFACE_TOOLS = ("render_surface", "update_surface_data")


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


@tool
def render_surface(surface_id: str, components: list[dict[str, Any]], data: dict[str, Any] | None = None) -> str:
    """Show a UI surface to the user. `components` is a flat A2UI v1.0 basic catalog list that includes id "root"."""
    messages = [
        a2ui_message("createSurface", surfaceId=surface_id, catalogId=CATALOG_ID),
        a2ui_message("updateComponents", surfaceId=surface_id, components=components),
    ]
    if data is not None:
        messages.append(a2ui_message("updateDataModel", surfaceId=surface_id, path="/", value=data))
    try:
        validate_messages(messages)
    except A2uiError as error:
        return f"{INVALID_PREFIX} {error}"
    return json.dumps(messages)


@tool
def update_surface_data(surface_id: str, values: dict[str, Any]) -> str:
    """Change values in a surface's data model. `values` maps JSON pointers such as "/greeting" to new values."""
    if not values or any(not path.startswith("/") for path in values):
        return f"{INVALID_PREFIX} every path must be a JSON pointer that starts with /."
    return json.dumps([
        a2ui_message("updateDataModel", surfaceId=surface_id, path=path, value=value)
        for path, value in values.items()
    ])


A2UI_TOOLS = [render_surface, update_surface_data]
