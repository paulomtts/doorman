from unittest.mock import Mock

import pytest

from app.modules.access.contract import (
    Allowed,
    AllowedListed,
    Check,
    CheckEach,
    CheckedEach,
    Conflicting,
    DeleteResource,
    DeleteResources,
    Denied,
    Done,
    GrantRole,
    GrantRoles,
    GrantsListed,
    GrantView,
    ListAllowed,
    ListGrants,
    PartlyDone,
    RegisterResource,
    RegisterResources,
    Rejected,
    Resource,
    RevokeRole,
    RevokeRoles,
    Unreachable,
    UserId,
)
from app.modules.apps.contract import Admitted, AppId, Limited, Passed

USER = "00000000-0000-0000-0000-00000000000a"
ISSUED = 1_767_225_601
CHECK = {"user_id": USER, "permission": "invoice:edit", "resource_type": "invoice", "resource_id": "1"}


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(Allowed(), '"allowed":true', id="allowed"),
        pytest.param(Denied(), '"allowed":false', id="denied"),
        pytest.param(Rejected("Unknown resource."), "Unknown resource.", id="rejected"),
        pytest.param(Unreachable(), "unavailable", id="a dependency down gives no allowed answer"),
    ],
)
def test_checking(client, result, shown):
    page = client(access=Mock(check=Mock(return_value=result))).post("/check", json=CHECK)
    assert shown in page.text


@pytest.mark.parametrize(
    "method, path, name",
    [
        pytest.param("put", "/resources/invoice/1", "register_resource", id="registering"),
        pytest.param("delete", "/resources/invoice/1", "delete_resource", id="deleting"),
        pytest.param("put", f"/resources/invoice/1/grants/{USER}/editor", "grant", id="granting"),
        pytest.param("delete", f"/resources/invoice/1/grants/{USER}/editor", "revoke", id="revoking"),
    ],
)
def test_a_change_is_done_for_the_calling_app_or_says_why_not(client, method, path, name):
    access = Mock(**{f"{name}.side_effect": [Done(), Rejected("No."), Unreachable()]})
    web = client(access=access)
    shown = [getattr(web, method)(path).text for _ in range(3)]
    assert shown[0] == "" and "No." in shown[1] and "unavailable" in shown[2]
    assert {call.args[0].app for call in getattr(access, name).call_args_list} == {"billing"}


@pytest.mark.parametrize(
    "method, path, name",
    [
        pytest.param("put", "/resources/invoice/1", "register_resource", id="registering"),
        pytest.param("delete", "/resources/invoice/1", "delete_resource", id="deleting"),
        pytest.param("put", f"/resources/invoice/1/grants/{USER}/editor", "grant", id="granting"),
        pytest.param("delete", f"/resources/invoice/1/grants/{USER}/editor", "revoke", id="revoking"),
    ],
)
def test_a_change_carries_when_the_callers_token_was_issued(client, method, path, name):
    access = Mock(**{f"{name}.return_value": Done()})
    getattr(client(access=access, authenticate=Admitted(AppId("billing"), ISSUED)), method)(path)
    assert getattr(access, name).call_args.args[0].issued_at == ISSUED


THING = Resource("invoice", "7")


@pytest.mark.parametrize(
    "method, path, name, command",
    [
        pytest.param("put", "/resources/invoice/7", "register_resource", RegisterResource("billing", THING), id="registering"),
        pytest.param("delete", "/resources/invoice/7", "delete_resource", DeleteResource("billing", THING), id="deleting"),
        pytest.param(
            "put", f"/resources/invoice/7/grants/{USER}/editor", "grant", GrantRole("billing", THING, USER, "editor"), id="granting"
        ),
        pytest.param(
            "delete", f"/resources/invoice/7/grants/{USER}/viewer", "revoke", RevokeRole("billing", THING, USER, "viewer"), id="revoking"
        ),
    ],
)
def test_a_path_becomes_exactly_that_command(client, method, path, name, command):
    access = Mock(**{f"{name}.return_value": Done()})
    getattr(client(access=access), method)(path)
    getattr(access, name).assert_called_once_with(command)


def test_a_check_body_becomes_exactly_that_command(client):
    access = Mock(check=Mock(return_value=Denied()))
    client(access=access).post("/check", json=CHECK)
    access.check.assert_called_once_with(Check("billing", USER, "invoice:edit", Resource("invoice", "1")))
    assert access.check_each.call_count == 0


SEVERAL = CHECK | {"permission": ["invoice:view", "invoice:edit"]}


@pytest.mark.parametrize(
    "result, status, shown",
    [
        pytest.param(
            CheckedEach((("invoice:view", True), ("invoice:edit", False))),
            200,
            {"allowed": {"invoice:view": True, "invoice:edit": False}},
            id="each permission answered",
        ),
        pytest.param(Rejected("The resource is not registered."), 422, {"detail": "The resource is not registered."}, id="rejected"),
        pytest.param(Unreachable(), 503, {"detail": "A dependency is unavailable."}, id="a dependency down gives no allowed answer"),
    ],
)
def test_checking_several_permissions(client, result, status, shown):
    page = client(access=Mock(check_each=Mock(return_value=result))).post("/check", json=SEVERAL)
    assert (page.status_code, page.json()) == (status, shown)


def test_a_check_body_with_a_list_becomes_exactly_that_command(client):
    access = Mock(check_each=Mock(return_value=CheckedEach(())))
    client(access=access).post("/check", json=SEVERAL)
    access.check_each.assert_called_once_with(CheckEach("billing", USER, ("invoice:view", "invoice:edit"), Resource("invoice", "1")))
    assert access.check.call_count == 0


@pytest.mark.parametrize(
    "permission",
    [
        pytest.param([], id="an empty list"),
        pytest.param(["a" * 62], id="a permission too long"),
        pytest.param([1], id="a permission that is not text"),
        pytest.param({"invoice:view": True}, id="neither text nor a list"),
    ],
)
def test_a_check_body_with_a_bad_list_never_reaches_the_controller(client, permission):
    access = Mock()
    page = client(access=access).post("/check", json=CHECK | {"permission": permission})
    assert (page.status_code, access.check.call_count, access.check_each.call_count) == (422, 0, 0)


def test_a_check_list_reaches_the_controller_whole_so_duplicates_count_once_toward_the_limit(client):
    access = Mock(check_each=Mock(return_value=CheckedEach((("invoice:view", True),))))
    page = client(access=access).post("/check", json=CHECK | {"permission": ["invoice:view"] * 21})
    assert (page.status_code, access.check_each.call_args.args[0].permissions) == (200, ("invoice:view",) * 21)


def test_several_permissions_count_as_one_check(client):
    web = client(access=Mock(check_each=Mock(return_value=CheckedEach(()))))
    web.post("/check", json=SEVERAL)
    counted = [(call.args[0].key.split(":")[0], call.args[0].limit) for call in web.app.state.apps.throttle.call_args_list]
    assert sorted(counted) == [("check-app", 600), ("check-ip", 1200)]


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(
            GrantsListed((GrantView("invoice", "7", USER, "editor"),)),
            f'{{"grants":[{{"resource_type":"invoice","resource_id":"7","user_id":"{USER}","role":"editor"}}]}}',
            id="each grant",
        ),
        pytest.param(Rejected("The app is disabled."), "The app is disabled.", id="a rejected listing"),
    ],
)
def test_listing_grants(client, result, shown):
    access = Mock(list_grants=Mock(return_value=result))
    assert shown in client(access=access).get("/grants").text
    access.list_grants.assert_called_once_with(ListGrants("billing"))


def test_listing_grants_is_counted_apart_with_ten_a_minute_for_the_app(client):
    web = client(access=Mock(list_grants=Mock(return_value=GrantsListed(()))))
    web.get("/grants")
    counted = {(call.args[0].key.split(":")[0], call.args[0].limit) for call in web.app.state.apps.throttle.call_args_list}
    assert counted == {("list-ip", 1200), ("list-app", 10)}


LISTING = {"user_id": USER, "permission": "invoice:view", "resource_type": "invoice"}


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(AllowedListed(("1", "2"), "2"), '{"resource_ids":["1","2"],"next":"2"}', id="a page and where the next starts"),
        pytest.param(AllowedListed(()), '{"resource_ids":[],"next":null}', id="the last page"),
        pytest.param(Rejected("The app has no such resource type or action."), "no such resource type", id="rejected"),
        pytest.param(Unreachable(), "unavailable", id="a dependency down gives no list"),
    ],
)
def test_listing_allowed_items(client, result, shown):
    assert shown in client(access=Mock(list_allowed=Mock(return_value=result))).post("/check/list", json=LISTING).text


@pytest.mark.parametrize(
    "body, command",
    [
        pytest.param(LISTING, ListAllowed("billing", USER, "invoice:view", "invoice"), id="the first page, of the most items"),
        pytest.param(
            LISTING | {"after": "7", "limit": 20}, ListAllowed("billing", USER, "invoice:view", "invoice", "7", 20), id="a later page"
        ),
    ],
)
def test_a_listing_body_becomes_exactly_that_command(client, body, command):
    access = Mock(list_allowed=Mock(return_value=AllowedListed(())))
    client(access=access).post("/check/list", json=body)
    access.list_allowed.assert_called_once_with(command)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(LISTING | {"user_id": "ana"}, id="a user ID that is not one"),
        pytest.param(LISTING | {"resource_id": "1"}, id="an unknown field"),
        pytest.param(LISTING | {"after": "a" * 129}, id="a place too long to be an item ID"),
    ],
)
def test_a_listing_body_that_is_not_valid_never_reaches_the_controller(client, body):
    access = Mock()
    client(access=access).post("/check/list", json=body)
    assert access.list_allowed.call_count == 0


def test_listing_allowed_items_is_counted_with_checks(client):
    web = client(access=Mock(list_allowed=Mock(return_value=AllowedListed(()))))
    web.post("/check/list", json=LISTING)
    counted = {(call.args[0].key.split(":")[0], call.args[0].limit) for call in web.app.state.apps.throttle.call_args_list}
    assert counted == {("check-ip", 1200), ("check-app", 600)}


BO = "00000000-0000-0000-0000-00000000000b"
LIST_CALLS = [
    pytest.param(
        "/resources/invoice/register",
        {"ids": ["1", "2", "1"]},
        "register_resources",
        RegisterResources("billing", "invoice", ("1", "2")),
        2,
        id="registering items",
    ),
    pytest.param(
        "/resources/invoice/register",
        {"ids": ["1"], "owner": USER, "role": "editor"},
        "register_resources",
        RegisterResources("billing", "invoice", ("1",), UserId(USER), "editor"),
        1,
        id="registering items with their owner",
    ),
    pytest.param(
        "/resources/invoice/delete",
        {"ids": ["1", "2"]},
        "delete_resources",
        DeleteResources("billing", "invoice", ("1", "2")),
        2,
        id="deleting items",
    ),
    pytest.param(
        "/resources/invoice/1/grant",
        {"user_ids": [USER, BO, USER], "roles": ["editor", "viewer"]},
        "grant_roles",
        GrantRoles("billing", Resource("invoice", "1"), (UserId(USER), UserId(BO)), ("editor", "viewer")),
        4,
        id="granting",
    ),
    pytest.param(
        "/resources/invoice/1/revoke",
        {"user_ids": [USER], "roles": ["editor", "editor"]},
        "revoke_roles",
        RevokeRoles("billing", Resource("invoice", "1"), (UserId(USER),), ("editor",)),
        1,
        id="revoking",
    ),
]


@pytest.mark.parametrize("path, body, name, command, changes", LIST_CALLS)
def test_a_call_with_lists_is_one_request_that_counts_each_change(client, path, body, name, command, changes):
    access = Mock(**{f"{name}.return_value": Done()})
    web = client(access=access)
    assert web.post(path, json=body).text == ""
    getattr(access, name).assert_called_once_with(command)
    counted = {(call.args[0].key.split(":")[0], call.args[0].amount) for call in web.app.state.apps.throttle.call_args_list}
    assert counted == {("ip", 1), ("app", 1)} | ({("ip", changes - 1), ("app", changes - 1)} if changes > 1 else set())


@pytest.mark.parametrize("path, body, name, command, changes", LIST_CALLS)
def test_a_call_with_lists_says_why_not_and_when_it_stopped_part_way(client, path, body, name, command, changes):
    stopped = PartlyDone("A dependency is unavailable. Some may have been made.", True)
    web = client(access=Mock(**{f"{name}.side_effect": [Rejected("No."), Unreachable(), stopped]}))
    shown = [web.post(path, json=body).text for _ in range(3)]
    assert ("No." in shown[0], "unavailable" in shown[1], "Some may have been made." in shown[2]) == (True, True, True)


def test_registering_items_that_would_take_one_from_someone_answers_409(client):
    taken = Conflicting("An item is already registered and someone else holds a role on it.")
    web = client(access=Mock(register_resources=Mock(return_value=taken)))
    shown = web.post("/resources/invoice/register", json={"ids": ["1"], "owner": USER, "role": "editor"})
    assert (shown.status_code, shown.json()) == (409, {"detail": taken.reason})


ONE_MORE = {"ids": ["1", "2"], "user_ids": [USER, BO]}


@pytest.mark.parametrize("path, body, name, command, changes", LIST_CALLS)
def test_a_limit_counted_per_change_refuses_the_whole_call(client, path, body, name, command, changes):
    access = Mock()
    web = client(access=access)
    web.app.state.apps.throttle.return_value = None
    web.app.state.apps.throttle.side_effect = lambda counted: Passed() if counted.counts_refused else Limited(30)
    shown = web.post(path, json=body | {key: value for key, value in ONE_MORE.items() if key in body}).text
    assert ("Too many requests" in shown, getattr(access, name).called) == (True, False)


@pytest.mark.parametrize(
    "path, body",
    [
        pytest.param("/resources/invoice/register", {"ids": "123"}, id="an ID given as text, not a list"),
        pytest.param("/resources/invoice/delete", {"ids": [str(n) for n in range(101)]}, id="more than a hundred items"),
        pytest.param("/resources/invoice/1/grant", {"user_ids": USER, "roles": ["editor"]}, id="a person given as text"),
        pytest.param("/resources/invoice/1/revoke", {"user_ids": [USER], "roles": "editor"}, id="a role given as text"),
        pytest.param("/resources/invoice/1/grant", {"user_ids": ["not-an-id"], "roles": ["editor"]}, id="a user ID that is not one"),
        pytest.param("/resources/invoice/register", {"ids": ["1"], "owner": USER}, id="an owner without a role"),
    ],
)
def test_a_list_that_is_not_one_never_reaches_the_controller(client, path, body):
    access = Mock()
    shown = client(access=access).post(path, json=body).text
    assert shown != ""
    assert access.mock_calls == []


def test_a_list_call_carries_when_the_callers_token_was_issued(client):
    access = Mock(grant_roles=Mock(return_value=Done()))
    client(access=access, authenticate=Admitted(AppId("billing"), ISSUED)).post(
        "/resources/invoice/1/grant", json={"user_ids": [USER], "roles": ["editor"]}
    )
    assert access.grant_roles.call_args.args[0].issued_at == ISSUED
