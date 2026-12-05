from unittest.mock import Mock

import pytest

from app.modules.access.contract import (
    AddRoles,
    Done,
    Invite,
    Invited,
    InvitedEach,
    InviteEach,
    Limited,
    ListMembers,
    Member,
    MembersListed,
    PartlyDone,
    Rejected,
    RemoveMembers,
    RemoveRoles,
    Unreachable,
    UserId,
)
from app.modules.apps.contract import Admitted, AppId

USER = "00000000-0000-0000-0000-00000000000a"
ISSUED = 1_767_225_601


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(Invited(UserId(USER)), USER, id="the user ID of an invited person"),
        pytest.param(Rejected("Bad address."), "Bad address.", id="a rejected invitation"),
        pytest.param(Unreachable(), "unavailable", id="a dependency down"),
    ],
)
def test_inviting(client, result, shown):
    access = Mock(invite=Mock(return_value=result))
    page = client(access=access).post("/invitations", json={"email": "a@example.com", "roles": ["viewer"]})
    assert shown in page.text
    access.invite.assert_called_once_with(Invite("billing", "a@example.com", ("viewer",)))


@pytest.mark.parametrize(
    "method, name, command",
    [
        pytest.param("put", "add_roles", AddRoles("billing", USER, ("editor",)), id="adding a role"),
        pytest.param("delete", "remove_roles", RemoveRoles("billing", USER, ("editor",)), id="removing a role"),
    ],
)
def test_a_role_change_acts_for_the_calling_app(client, method, name, command):
    access = Mock(**{f"{name}.return_value": Done()})
    page = getattr(client(access=access), method)(f"/users/{USER}/roles/editor")
    assert page.text == ""
    getattr(access, name).assert_called_once_with(command)


@pytest.mark.parametrize(
    "method, path, body, name, result",
    [
        pytest.param("post", "/invitations", {"email": "a@example.com"}, "invite", Invited(UserId(USER)), id="inviting"),
        pytest.param("put", f"/users/{USER}/roles/editor", None, "add_roles", Done(), id="adding a role"),
        pytest.param("delete", f"/users/{USER}/roles/editor", None, "remove_roles", Done(), id="removing a role"),
    ],
)
def test_a_change_carries_when_the_callers_token_was_issued(client, method, path, body, name, result):
    access = Mock(**{f"{name}.return_value": result})
    client(access=access, authenticate=Admitted(AppId("billing"), ISSUED)).request(method.upper(), path, json=body)
    assert getattr(access, name).call_args.args[0].issued_at == ISSUED


def test_a_user_id_that_is_not_one_never_reaches_the_controller(client):
    access = Mock()
    page = client(access=access).put("/users/not-an-id/roles/editor")
    assert "uuid" in page.text.lower()
    assert access.mock_calls == []


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(
            MembersListed((Member(UserId(USER), "a@example.com", ("editor", "member")),)),
            f'{{"members":[{{"user_id":"{USER}","email":"a@example.com","roles":["editor","member"]}}]}}',
            id="each member with their address and roles",
        ),
        pytest.param(Rejected("The app is disabled."), "The app is disabled.", id="a rejected listing"),
        pytest.param(Unreachable(), "unavailable", id="a dependency down"),
    ],
)
def test_listing_members(client, result, shown):
    access = Mock(list_members=Mock(return_value=result))
    assert shown in client(access=access).get("/members").text
    access.list_members.assert_called_once_with(ListMembers("billing"))


def test_listing_members_is_counted_apart_with_ten_a_minute_for_the_app(client):
    web = client(access=Mock(list_members=Mock(return_value=MembersListed(()))))
    web.get("/members")
    counted = {(call.args[0].key.split(":")[0], call.args[0].limit) for call in web.app.state.apps.throttle.call_args_list}
    assert counted == {("list-ip", 1200), ("list-app", 10)}


BO = "00000000-0000-0000-0000-00000000000b"


@pytest.mark.parametrize(
    "path, body, name, command, changes",
    [
        pytest.param(
            f"/users/{USER}/roles/add",
            {"roles": ["editor", "viewer", "editor"]},
            "add_roles_each",
            AddRoles("billing", UserId(USER), ("editor", "viewer")),
            2,
            id="adding roles",
        ),
        pytest.param(
            f"/users/{USER}/roles/remove",
            {"roles": ["editor"]},
            "remove_roles_each",
            RemoveRoles("billing", UserId(USER), ("editor",)),
            1,
            id="removing roles",
        ),
        pytest.param(
            "/members/remove",
            {"user_ids": [USER, BO, USER]},
            "remove_members",
            RemoveMembers("billing", (UserId(USER), UserId(BO))),
            2,
            id="removing people",
        ),
    ],
)
def test_a_call_with_a_list_is_one_request_that_counts_each_change(client, path, body, name, command, changes):
    stopped = PartlyDone("The app is disabled. Some may have been made.", False)
    access = Mock(**{f"{name}.side_effect": [Done(), Rejected("No."), stopped]})
    web = client(access=access)
    shown = [web.post(path, json=body).text for _ in range(3)]
    assert (shown[0], "No." in shown[1], "Some may have been made." in shown[2]) == ("", True, True)
    assert getattr(access, name).call_args.args[0] == command
    amounts = sorted(call.args[0].amount for call in web.app.state.apps.throttle.call_args_list if call.args[0].key.startswith("app:"))
    assert amounts == sorted([1, 1, 1] + ([changes - 1] * 3 if changes > 1 else []))


@pytest.mark.parametrize(
    "path, body",
    [
        pytest.param(f"/users/{USER}/roles/add", {"roles": "editor"}, id="a role given as text, not a list"),
        pytest.param(f"/users/{USER}/roles/remove", {"roles": [str(n) for n in range(101)]}, id="more than a hundred roles"),
        pytest.param("/members/remove", {"user_ids": USER}, id="a person given as text"),
        pytest.param("/invitations", {"email": ["a@example.com"] * 101}, id="more than a hundred addresses"),
    ],
)
def test_a_list_that_is_not_one_never_reaches_the_controller(client, path, body):
    access = Mock()
    assert client(access=access).post(path, json=body).text != ""
    assert access.mock_calls == []


EMAILS = ["ana@example.com", "Ana@Example.com", "bo+news@example.com"]


def test_inviting_a_list_answers_each_address_and_counts_each_address_given_as_a_change(client):
    users = InvitedEach((("ana@example.com", UserId(USER)), ("Ana@Example.com", UserId(USER)), ("bo+news@example.com", UserId(BO))))
    access = Mock(invite_each=Mock(return_value=users))
    web = client(access=access)
    page = web.post("/invitations", json={"email": [*EMAILS, EMAILS[0]], "roles": ["viewer"]})
    assert page.json() == {"user_ids": {"ana@example.com": USER, "Ana@Example.com": USER, "bo+news@example.com": BO}}
    access.invite_each.assert_called_once_with(InviteEach("billing", (*EMAILS, EMAILS[0]), ("viewer",)))
    amounts = sorted(call.args[0].amount for call in web.app.state.apps.throttle.call_args_list if call.args[0].key.startswith("app:"))
    assert amounts == [1, 2]


@pytest.mark.parametrize("path", ["single", "list"])
def test_a_limit_on_invitations_answers_429_with_when_to_come_back(client, path):
    access = Mock(invite=Mock(return_value=Limited(42)), invite_each=Mock(return_value=Limited(42)))
    page = client(access=access).post("/invitations", json={"email": "a@example.com" if path == "single" else ["a@example.com"]})
    assert (page.status_code, page.headers["Retry-After"], page.json()) == (429, "42", {"detail": "Too many requests."})


def test_an_invitation_list_that_stops_part_way_says_so(client):
    stopped = PartlyDone("A dependency is unavailable. Some may have been made.", True, ("ana@example.com",))
    shown = client(access=Mock(invite_each=Mock(return_value=stopped))).post("/invitations", json={"email": EMAILS}).text
    assert "Some may have been made." in shown
