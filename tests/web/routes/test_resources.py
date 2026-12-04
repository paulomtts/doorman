from unittest.mock import Mock

import pytest

from app.modules.access.contract import (
    Allowed,
    Check,
    DeleteResource,
    Denied,
    Done,
    GrantRole,
    RegisterResource,
    Rejected,
    Resource,
    RevokeRole,
    Unreachable,
)

USER = "00000000-0000-0000-0000-00000000000a"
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
