from unittest.mock import Mock

import pytest

from app.modules.access.contract import AddRoles, Done, Invite, Invited, Rejected, RemoveRoles, Unreachable, UserId

USER = "00000000-0000-0000-0000-00000000000a"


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


def test_a_user_id_that_is_not_one_never_reaches_the_controller(client):
    access = Mock()
    page = client(access=access).put("/users/not-an-id/roles/editor")
    assert "uuid" in page.text.lower()
    assert access.mock_calls == []
