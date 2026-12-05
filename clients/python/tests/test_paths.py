"""Names and IDs go into URLs: none can add, remove or climb out of a path segment."""

import pytest
from conftest import USER

UNSAFE = [
    pytest.param("a/b", id="a slash"),
    pytest.param("..", id="a parent"),
    pytest.param(".", id="the same folder"),
    pytest.param("", id="empty"),
]


@pytest.mark.parametrize("value", UNSAFE)
@pytest.mark.parametrize(
    "call",
    [
        pytest.param(lambda d, v: d.items.register(v, "7"), id="item type"),
        pytest.param(lambda d, v: d.items.delete("invoice", v), id="item ID"),
        pytest.param(lambda d, v: d.items.grant("invoice", "7", v, "viewer"), id="user ID"),
        pytest.param(lambda d, v: d.items.revoke("invoice", "7", USER, v), id="role on an item"),
        pytest.param(lambda d, v: d.members.add_role(v, "viewer"), id="member"),
        pytest.param(lambda d, v: d.members.remove_role(USER, v), id="app-wide role"),
    ],
)
async def test_an_unsafe_segment_is_refused_before_anything_is_sent(doorman, server, call, value):
    with pytest.raises(ValueError, match="path segment"):
        await call(doorman, value)
    assert server.sent == []


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(lambda o, v: o.disable(v), id="disable"),
        pytest.param(lambda o, v: o.enable(v), id="enable"),
        pytest.param(lambda o, v: o.renew_secret(v), id="renew"),
    ],
)
async def test_an_operator_names_one_app_only(operator, server, call):
    with pytest.raises(ValueError, match="path segment"):
        await call(operator, "../registration-tokens")
    assert server.sent == []


@pytest.mark.parametrize(
    "item, sent",
    [
        pytest.param("a?b#c", "a%3Fb%23c", id="query and fragment marks"),
        pytest.param("%2F", "%252F", id="an encoded slash stays literal"),
        pytest.param("..x", "..x", id="dots inside a name"),
        pytest.param("é ü", "%C3%A9%20%C3%BC", id="spaces and letters"),
        pytest.param("a\\b", "a%5Cb", id="a backslash"),
    ],
)
async def test_other_characters_are_sent_escaped_within_their_segment(doorman, server, item, sent):
    await doorman.items.register("invoice", item)
    assert server.to_doorman()[-1].path == f"/resources/invoice/{sent}"


@pytest.mark.parametrize("value", [pytest.param(7, id="a number"), pytest.param(None, id="nothing")])
async def test_a_segment_must_be_text(doorman, server, value):
    with pytest.raises(ValueError, match="path segment"):
        await doorman.items.register("invoice", value)
    assert server.sent == []
