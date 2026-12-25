from examples.a2ui_form import make_tools, run


def test_form_round_trip():
    result = run()
    kinds = [next(key for key in item if key != "version") for _, item in result["trace"]]
    assert kinds == ["createSurface", "updateComponents", "updateDataModel", "action", "updateDataModel"]
    assert [direction for direction, _ in result["trace"]] == (
        ["agent -> renderer"] * 3 + ["renderer -> agent"] + ["agent -> renderer"]
    )
    # The renderer resolved the binding before it sent the action.
    assert result["actions"][0]["context"] == {"name": "Ada"}
    assert result["actions"][0]["sourceComponentId"] == "submit"
    assert result["greeting"] == "Welcome aboard, Ada!"
    assert result["reply"] == "I greeted the teammate on the welcome form."


def test_invalid_surfaces_are_never_sent():
    outbox: list[dict] = []
    render_surface, _ = make_tools(outbox)
    unknown = render_surface.invoke({"surface_id": "bad", "components": [{"id": "root", "component": "Nope"}]})
    dangling = render_surface.invoke({
        "surface_id": "bad",
        "components": [{"id": "root", "component": "Column", "children": ["missing"]}],
    })
    assert unknown.startswith("Invalid A2UI, nothing was shown")
    assert dangling.startswith("Invalid A2UI, nothing was shown")
    assert outbox == []
