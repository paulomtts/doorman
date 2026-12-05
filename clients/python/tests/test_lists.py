"""Calls that take one value or a list: a list is one request, text is always one value, and nothing doorman would
refuse for its size or shape is sent."""

import httpx
import pytest
from conftest import OTHER_USER, USER, a_token

from doorman_client import DoormanError, NotAllowed, Principal

PRINCIPAL = Principal(USER, frozenset({"member"}), {})


@pytest.mark.parametrize(
    "call, path",
    [
        pytest.param(lambda d: d.items.register("invoice", "123"), "/resources/invoice/123", id="an item ID"),
        pytest.param(lambda d: d.items.delete("invoice", "123"), "/resources/invoice/123", id="an item ID to delete"),
        pytest.param(lambda d: d.items.grant("invoice", "7", USER, "editor"), f"/resources/invoice/7/grants/{USER}/editor", id="a grant"),
        pytest.param(
            lambda d: d.items.revoke("invoice", "7", PRINCIPAL, "editor"), f"/resources/invoice/7/grants/{USER}/editor", id="a revocation"
        ),
        pytest.param(lambda d: d.members.add_role(USER, "editor"), f"/users/{USER}/roles/editor", id="a role"),
        pytest.param(lambda d: d.members.remove_role(USER, "editor"), f"/users/{USER}/roles/editor", id="a role to remove"),
        pytest.param(lambda d: d.members.remove(USER), f"/users/{USER}/roles/member", id="a person"),
    ],
)
async def test_text_is_one_value_never_a_list_of_its_characters(doorman, server, call, path):
    await call(doorman)
    assert [request.path for request in server.to_doorman()] == [path]


async def test_an_invitation_of_one_address_with_one_role_given_as_text(doorman, server):
    server.on("POST", "/invitations", httpx.Response(200, json={"user_id": USER}))
    assert await doorman.members.invite("ana@example.com", "editor") == USER
    assert server.to_doorman()[-1].json == {"email": "ana@example.com", "roles": ["editor"]}


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(lambda d: d.items.register("invoice", [str(n) for n in range(101)]), id="items"),
        pytest.param(lambda d: d.items.delete("invoice", [str(n) for n in range(101)]), id="items to delete"),
        pytest.param(lambda d: d.items.grant("invoice", "7", [USER, OTHER_USER], [f"r{n}" for n in range(51)]), id="people times roles"),
        pytest.param(lambda d: d.items.revoke("invoice", "7", [USER] * 2, [f"r{n}" for n in range(101)]), id="roles to revoke"),
        pytest.param(lambda d: d.members.invite([f"a{n}@example.com" for n in range(101)]), id="addresses"),
        pytest.param(lambda d: d.members.add_role(USER, [f"r{n}" for n in range(101)]), id="roles"),
        pytest.param(lambda d: d.members.remove([f"user-{n}" for n in range(101)]), id="people"),
    ],
)
async def test_more_than_a_hundred_changes_are_refused_before_anything_is_sent(doorman, server, call):
    with pytest.raises(ValueError, match="at most 100"):
        await call(doorman)
    assert server.sent == []


async def test_values_in_a_body_are_sent_as_given_not_escaped(doorman, server):
    await doorman.items.register("invoice", ["a b", "é"], owner=USER, role="note taker")
    assert server.to_doorman()[-1].json == {"ids": ["a b", "é"], "owner": USER, "role": "note taker"}


async def test_one_item_with_its_owner_is_sent_as_given_not_escaped(doorman, server):
    await doorman.items.register("invoice", "a b", owner=USER, role="note taker")
    assert server.to_doorman()[-1].json == {"ids": ["a b"], "owner": USER, "role": "note taker"}


async def test_duplicates_count_once(doorman, server):
    await doorman.items.register("invoice", ["7"] * 150)
    await doorman.items.grant("invoice", "7", [USER, PRINCIPAL] * 60, ["editor"] * 60)
    assert [request.json for request in server.to_doorman()] == [{"ids": ["7"]}, {"user_ids": [USER], "roles": ["editor"]}]


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(lambda d: d.items.register("invoice", [b"7"]), id="bytes in a list"),
        pytest.param(lambda d: d.items.delete("invoice", b"7"), id="bytes for a list"),
        pytest.param(lambda d: d.items.grant("invoice", "7", {USER: 1}, "editor"), id="a mapping"),
        pytest.param(lambda d: d.items.register("invoice", ["7", "a/b"]), id="one unsafe ID"),
        pytest.param(lambda d: d.members.add_role(USER, ["editor", ".."]), id="one unsafe role"),
        pytest.param(lambda d: d.members.remove([USER, "a/b"]), id="one unsafe person"),
        pytest.param(lambda d: d.members.invite(["ana@example.com", 7]), id="an address that is not text"),
        pytest.param(lambda d: d.items.register("invoice", ["7"], owner=USER), id="an owner without a role"),
    ],
)
async def test_a_list_doorman_could_not_take_is_refused_before_anything_is_sent(doorman, server, call):
    with pytest.raises(ValueError, match="text|path segment|role"):
        await call(doorman)
    assert server.sent == []


async def test_an_invitation_of_several_answers_each_address_as_given(doorman, server):
    answer = {"user_ids": {"Ana@Example.com": USER, "ana@example.com": USER}}
    server.on("POST", "/invitations", httpx.Response(200, json=answer))
    assert await doorman.members.invite(("Ana@Example.com", "ana@example.com")) == answer["user_ids"]


async def test_an_invitation_answer_missing_an_address_is_an_error(doorman, server):
    server.on("POST", "/invitations", httpx.Response(200, json={"user_ids": {"ana@example.com": USER}}))
    with pytest.raises(DoormanError, match="every address"):
        await doorman.members.invite(["ana@example.com", "bo@example.com"])


async def test_empty_lists_are_one_request_that_changes_nothing(doorman, server):
    server.on("POST", "/invitations", httpx.Response(200, json={"user_ids": {}}))
    assert await doorman.members.invite([]) == {}
    await doorman.items.register("invoice", [])
    assert [request.json for request in server.to_doorman()] == [{"email": [], "roles": []}, {"ids": []}]


async def test_a_call_that_stopped_part_way_says_so_and_is_not_sent_again(doorman, server):
    detail = "A dependency is unavailable. The call stopped part-way: some of its changes may have been made."
    server.on("POST", "/resources/invoice/7/grant", httpx.Response(503, json={"detail": detail}))
    with pytest.raises(DoormanError, match="part-way") as stopped:
        await doorman.items.grant("invoice", "7", [USER, OTHER_USER], "editor")
    assert (stopped.value.status, len(server.to_doorman())) == (503, 1)


@pytest.mark.parametrize(
    "call, action",
    [
        pytest.param(lambda d: d.members.add_role(USER, ["editor", "viewer"]), "add", id="roles given"),
        pytest.param(lambda d: d.members.remove_role(USER, ["editor", "viewer"]), "remove", id="roles taken"),
    ],
)
async def test_a_list_of_roles_that_stopped_part_way_says_so_and_is_not_sent_again(doorman, server, call, action):
    detail = "A dependency is unavailable. The call stopped part-way: some of its changes may have been made."
    server.on("POST", f"/users/{USER}/roles/{action}", httpx.Response(503, json={"detail": detail}))
    with pytest.raises(DoormanError, match="part-way") as stopped:
        await call(doorman)
    assert (stopped.value.status, len(server.to_doorman())) == (503, 1)


def check(answers):
    return httpx.Response(200, json={"allowed": answers})


@pytest.mark.parametrize(
    "answers, error, missing",
    [
        pytest.param({"invoice:view": True, "invoice:edit": True}, None, None, id="every permission held passes"),
        pytest.param({"invoice:view": True, "invoice:edit": False}, NotAllowed, "invoice:edit", id="one missing is not allowed"),
        pytest.param({"invoice:view": True}, DoormanError, "every permission", id="one unanswered raises"),
    ],
)
async def test_require_with_a_list_needs_every_permission(doorman, server, answers, error, missing):
    server.on("POST", "/check", check(answers))
    if missing is None:
        assert await doorman.require(PRINCIPAL, ["invoice:view", "invoice:edit"], "7") == PRINCIPAL
    else:
        with pytest.raises(error, match=missing):
            await doorman.require(PRINCIPAL, ["invoice:view", "invoice:edit"], "7")
    assert server.to_doorman()[-1].json["permission"] == ["invoice:view", "invoice:edit"]


@pytest.mark.parametrize(
    "permissions",
    [
        pytest.param([], id="an empty list"),
        pytest.param((), id="an empty tuple"),
        pytest.param(iter(()), id="nothing to walk"),
        pytest.param(["invoice:view", "report:view"], id="several types"),
    ],
)
async def test_require_with_an_empty_or_mixed_list_is_an_error_never_a_pass(doorman, server, permissions):
    with pytest.raises(ValueError, match="(?i)permission"):
        await doorman.require(PRINCIPAL, permissions, "7")
    assert server.sent == []


async def test_require_with_a_list_verifies_a_token_first(doorman, server):
    server.on("POST", "/check", check({"invoice:view": True}))
    assert (await doorman.require(a_token(), ["invoice:view"], "7")).user_id == USER
