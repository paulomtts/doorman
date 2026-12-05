"""Items beyond one call each: pages walked for the caller, and an item registered with its owner."""

import httpx
import pytest
from conftest import USER

from doorman_client import DoormanError, Permissions


def pages(*answers):
    return [httpx.Response(200, json={"resource_ids": ids, "next": following}) for ids, following in answers]


@pytest.mark.parametrize(
    "answers, found",
    [
        pytest.param([(["1", "2"], None)], ["1", "2"], id="one page"),
        pytest.param([(["1"], "1"), ([], "5"), (["9"], None)], ["1", "9"], id="an empty page that still has a next"),
        pytest.param([(["1"], "1"), (["2"], "2"), ([], None)], ["1", "2"], id="short pages and an empty last one"),
        pytest.param([([], None)], [], id="nothing"),
    ],
)
async def test_every_page_is_walked(doorman, server, answers, found):
    server.on("POST", "/check/list", pages(*answers))
    assert [item async for item in doorman.items.visible_to(USER, "invoice:view", page_size=2)] == found
    assert [request.json["after"] for request in server.to_doorman()] == [None, *(following for _, following in answers[:-1])]
    assert {request.json["limit"] for request in server.to_doorman()} == {2}


async def test_a_page_that_comes_back_again_stops_the_walk(doorman, server):
    server.on("POST", "/check/list", pages((["1"], "1"), (["1"], "1")))
    with pytest.raises(DoormanError, match="same page"):
        _ = [item async for item in doorman.items.visible_to(USER, "invoice:view")]
    assert len(server.to_doorman()) == 2


@pytest.mark.parametrize("size", [pytest.param(0, id="none"), pytest.param(101, id="more than doorman gives")])
async def test_a_page_size_is_what_doorman_allows(doorman, size):
    with pytest.raises(ValueError, match="page_size"):
        _ = [item async for item in doorman.items.visible_to(USER, "invoice:view", page_size=size)]


async def test_a_permission_names_its_type(doorman, server):
    with pytest.raises(ValueError, match="type:action"):
        await doorman.items.can(USER, "view", "7")
    assert server.sent == []


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(httpx.Response(422, json={"detail": "The app has no such role."}), id="a role doorman refuses"),
        pytest.param(httpx.Response(409, json={"detail": "The item already has other grants."}), id="someone else's item"),
    ],
)
async def test_an_item_with_its_owner_is_one_request_and_never_deleted_on_a_refusal(doorman, server, answer):
    server.on("POST", "/resources/invoice/register", answer)
    with pytest.raises(DoormanError) as refused:
        await doorman.items.register("invoice", "7", owner=USER, role="editor")
    assert refused.value.status == answer.status_code
    assert [(r.method, r.path, r.json) for r in server.to_doorman()] == [
        ("POST", "/resources/invoice/register", {"ids": ["7"], "owner": USER, "role": "editor"})
    ]


async def test_an_owner_needs_a_role(doorman, server):
    with pytest.raises(ValueError, match="role"):
        await doorman.items.register("invoice", "7", owner=USER)
    assert server.sent == []


@pytest.mark.parametrize(
    "answers, truth",
    [
        pytest.param({"invoice:view": True, "invoice:edit": True}, True, id="every one held"),
        pytest.param({"invoice:view": True, "invoice:edit": False}, False, id="some held"),
        pytest.param({"invoice:view": False, "invoice:edit": False}, False, id="none held"),
    ],
)
async def test_several_permissions_read_as_a_dict_and_are_true_only_when_all_are_held(doorman, server, answers, truth):
    server.on("POST", "/check", httpx.Response(200, json={"allowed": answers}))
    may = await doorman.items.can(USER, ["invoice:view", "invoice:edit"], "7")
    assert isinstance(may, Permissions)
    assert (bool(may), may == answers, dict(may.items()), may["invoice:view"]) == (truth, True, answers, answers["invoice:view"])


def test_an_empty_answer_is_never_true():
    assert not Permissions({})


async def test_a_permission_asked_twice_is_sent_once(doorman, server):
    server.on("POST", "/check", httpx.Response(200, json={"allowed": {"invoice:view": True}}))
    may = await doorman.items.can(USER, ["invoice:view", "invoice:view"], "7")
    assert (server.to_doorman()[-1].json["permission"], may) == (["invoice:view"], {"invoice:view": True})


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(httpx.Response(503, json={"detail": "A dependency is unavailable."}), id="doorman could not answer"),
        pytest.param(httpx.Response(422, json={"detail": "The resource is not registered."}), id="doorman refused"),
        pytest.param(httpx.Response(200, json={"allowed": True}), id="a single answer to a list"),
        pytest.param(httpx.Response(200, json={"allowed": {"invoice:view": True}}), id="a permission left unanswered"),
        pytest.param(httpx.Response(200, json={"allowed": {"invoice:view": "yes", "invoice:edit": 1}}), id="answers that are not true"),
    ],
)
async def test_several_permissions_that_cannot_be_answered_are_all_no(doorman, server, answer, caplog):
    server.on("POST", "/check", answer)
    may = await doorman.items.can(USER, ["invoice:view", "invoice:edit"], "7")
    assert (may, bool(may)) == ({"invoice:view": False, "invoice:edit": False}, False)
    assert "permission check failed" in caplog.text


@pytest.mark.parametrize(
    "permissions, problem",
    [
        pytest.param([], "1 to 20", id="none"),
        pytest.param([f"invoice:a{n}" for n in range(21)], "1 to 20", id="more than twenty"),
        pytest.param(["invoice:view", "report:view"], "one type", id="of two types"),
        pytest.param(["invoice:view", "view"], "type:action", id="one not written type:action"),
        pytest.param("invoice", "type:action", id="text that is not a permission"),
    ],
)
async def test_several_permissions_are_checked_before_sending(doorman, server, permissions, problem):
    with pytest.raises(ValueError, match=problem):
        await doorman.items.can(USER, permissions, "7")
    assert server.sent == []
