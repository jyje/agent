from agent_workbench_core import (
    INVALID_PREFIX,
    FakeLLM,
    build_chat_agent,
    render_surface,
    surface_messages,
    update_surface_data,
)

from examples.a2ui_form import run


def kinds(messages):
    return [next(key for key in item if key != "version") for item in messages]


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
    unknown = render_surface.invoke({"surface_id": "bad", "components": [{"id": "root", "component": "Nope"}]})
    dangling = render_surface.invoke({
        "surface_id": "bad",
        "components": [{"id": "root", "component": "Column", "children": ["missing"]}],
    })
    for result in (unknown, dangling):
        assert result.startswith(INVALID_PREFIX)
        assert surface_messages(result) == []


def test_data_updates_need_json_pointers():
    assert update_surface_data.invoke({"surface_id": "s", "values": {"greeting": "hi"}}).startswith(INVALID_PREFIX)
    messages = surface_messages(update_surface_data.invoke({"surface_id": "s", "values": {"/greeting": "hi"}}))
    assert messages == [{"version": "1.0", "updateDataModel": {"surfaceId": "s", "path": "/greeting", "value": "hi"}}]


def test_chat_agent_runs_the_gallery_scenarios():
    agent = build_chat_agent(FakeLLM())
    config = {"configurable": {"thread_id": "a2ui-gallery"}}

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
