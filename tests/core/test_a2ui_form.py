from agent_workbench_core import (
    INVALID_PREFIX,
    SURFACE_TOOLS,
    SURFACES_KEY,
    FakeLLM,
    build_chat_agent,
    render_surface,
    surface_messages,
    update_surface_data,
)
from langchain_core.messages import ToolMessage

from examples.a2ui_form import run


def kinds(messages):
    return [next(key for key in item if key != "version") for item in messages]


TEXT = [{"id": "root", "component": "Text", "text": {"@path": "/greeting"}}]


def show(surface_id="s", components=TEXT, history=()):
    return render_surface.invoke({"surface_id": surface_id, "components": components, "history": list(history)})


def update(values, surface_id="s", history=()):
    return update_surface_data.invoke({"surface_id": surface_id, "values": values, "history": list(history)})


def shown(*results):
    return [ToolMessage(result, name="render_surface", tool_call_id=str(i)) for i, result in enumerate(results)]


def test_form_round_trip():
    result = run()
    assert kinds([item for _, item in result["trace"]]) == [
        "createSurface", "updateComponents", "updateDataModel",
        "action",
        "updateDataModel", "updateDataModel",
    ]
    assert [direction for direction, _ in result["trace"]] == (
        ["agent -> renderer"] * 3 + ["renderer -> agent"] + ["agent -> renderer"] * 2
    )
    # The renderer resolved the binding before it sent the action.
    assert result["actions"][0]["context"] == {"name": "Ada"}
    assert result["actions"][0]["sourceComponentId"] == "submit"
    assert result["greeting"] == "Welcome aboard, Ada!"
    assert result["reply"] == "I updated the welcome surface."


def test_invalid_surfaces_are_never_sent():
    unknown = show(components=[{"id": "root", "component": "Nope"}])
    dangling = show(components=[{"id": "root", "component": "Column", "children": ["missing"]}])
    for result in (unknown, dangling):
        assert result.startswith(INVALID_PREFIX)
        assert surface_messages(result) == []


def test_data_updates_need_json_pointers_and_a_shown_surface():
    history = shown(show())
    for values in ({}, {"greeting": "hi"}, {"/a~b": "hi"}):
        assert update(values, history=history).startswith(INVALID_PREFIX)
    assert "Surface not found" in update({"/greeting": "hi"}, surface_id="typo", history=history)
    assert surface_messages(update({"/greeting": "hi"}, history=history)) == [
        {"version": "1.0", "updateDataModel": {"surfaceId": "s", "path": "/greeting", "value": "hi"}},
    ]


def test_showing_a_surface_again_replaces_it():
    first = show()
    again = show(history=shown(first))
    assert kinds(surface_messages(again)) == ["deleteSurface", "createSurface", "updateComponents"]
    # A third time the history already holds a replacement, and another surface is left alone.
    assert kinds(surface_messages(show(history=shown(first, again))))[0] == "deleteSurface"
    assert kinds(surface_messages(show("other", history=shown(first))))[0] == "createSurface"


def test_surface_tools_are_only_offered_to_clients_that_draw_surfaces():
    class Recorder(FakeLLM):
        def bind_tools(self, tools, **kwargs):
            offered.append({getattr(tool, "name", None) or tool.get("name") for tool in tools})
            return super().bind_tools(tools, **kwargs)

        def _generate(self, messages, *args, **kwargs):
            prompts.append(messages[0].text)
            return super()._generate(messages, *args, **kwargs)

    offered: list[set] = []
    prompts: list[str] = []
    agent = build_chat_agent(Recorder())

    def ask(**configurable):
        offered.clear()
        prompts.clear()
        config = {"configurable": {"thread_id": str(configurable), **configurable}}
        messages = agent.invoke({"messages": [("human", "Ask the new teammate for their name.")]}, config)["messages"]
        return [message.name for message in messages if message.type == "tool"]

    assert ask() == []
    assert not offered[0] & set(SURFACE_TOOLS) and "count_words" in offered[0]
    assert "render_surface" not in prompts[0]
    assert ask(**{SURFACES_KEY: True}) == ["render_surface"]
    assert set(SURFACE_TOOLS) <= offered[0]
    assert "render_surface" in prompts[0] and "count_words" in prompts[0]


def test_chat_agent_runs_the_gallery_scenarios():
    agent = build_chat_agent(FakeLLM())
    config = {"configurable": {"thread_id": "a2ui-gallery", SURFACES_KEY: True}}

    def ask(prompt: str):
        messages = agent.invoke({"messages": [("human", prompt)]}, config)["messages"]
        last_human = max(index for index, message in enumerate(messages) if message.type == "human")
        return messages[last_human + 1:]

    form = ask("Ask the new teammate for their name.")
    assert [(message.type, message.name) for message in form[:2]] == [("ai", None), ("tool", "render_surface")]
    assert kinds(surface_messages(form[1].text)) == ["createSurface", "updateComponents", "updateDataModel"]
    assert form[-1].text == "The welcome surface is on screen. I am waiting for the user."

    answered = ask('A2UI action submit on surface welcome: {"name": "Ada"}')
    updates = surface_messages(answered[1].text)
    assert [item["updateDataModel"]["value"] for item in updates] == ["Ada", "Welcome aboard, Ada!"]

    rejected = ask("Show a chart of last week's builds.")
    assert rejected[1].text.startswith(INVALID_PREFIX)
    assert rejected[-1].text.startswith("The catalog has no such component")
