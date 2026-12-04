from unittest.mock import Mock

import pytest

from app.modules.access.contract import Invited
from app.modules.apps.contract import Limited, Passed, Refused, Unreachable


@pytest.mark.parametrize(
    "answers, method, path, shown",
    [
        pytest.param(dict(authenticate=Refused()), "put", "/resources/invoice/1", "not a registered, enabled app", id="a refused app"),
        pytest.param(dict(authenticate=Unreachable()), "put", "/resources/invoice/1", "unavailable", id="unreachable keys for an app"),
        pytest.param(dict(throttle=Limited()), "put", "/resources/invoice/1", "Too many requests", id="too many requests"),
        pytest.param(
            dict(authenticate_operator=Refused()),
            "post",
            "/registration-tokens",
            "not an operator's",
            id="someone who is not an operator",
        ),
        pytest.param(
            dict(authenticate_operator=Unreachable()), "post", "/registration-tokens", "unavailable", id="unreachable keys for an operator"
        ),
    ],
)
def test_a_caller_that_may_not_pass_is_told_why(client, answers, method, path, shown):
    access = Mock()
    page = getattr(client(access=access, **answers), method)(path)
    assert shown in page.text
    assert access.mock_calls == []


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/registration-tokens", id="an operator route"),
        pytest.param("/invitations", id="an app route"),
    ],
)
def test_a_request_without_a_token_is_turned_away(client, path):
    page = client().post(path, headers={"Authorization": ""}, json={"email": "a@example.com"})
    assert "A bearer token is required" in page.text


def limits_only(prefix):
    return lambda command: Limited() if command.key.startswith(prefix) else Passed()


@pytest.mark.parametrize(
    "prefix, allowed, method, path, authenticates",
    [
        pytest.param("ip:", 1200, "put", "/resources/invoice/1", False, id="an address, before its token is read"),
        pytest.param("app:billing", 600, "put", "/resources/invoice/1", True, id="one app"),
        pytest.param("operator:", 600, "post", "/registration-tokens", False, id="operator requests from an address"),
        pytest.param("register:", 10, "post", "/apps", False, id="registrations from an address"),
        pytest.param("invite:billing:", 3, "post", "/invitations", True, id="invitations to one address"),
    ],
)
def test_each_kind_of_caller_has_its_own_limit(client, prefix, allowed, method, path, authenticates):
    access = Mock()
    web = client(access=access)
    apps = web.app.state.apps
    apps.throttle.return_value, apps.throttle.side_effect = None, limits_only(prefix)
    body = {"name": "billing", "redirect_uris": [], "email": "Ana@Example.com"} if method == "post" else None
    page = web.request(method.upper(), path, json=body if path != "/invitations" else {"email": "Ana@Example.com"})
    assert "Too many requests" in page.text
    assert [call.args[0].limit for call in apps.throttle.call_args_list if call.args[0].key.startswith(prefix)] == [allowed]
    assert apps.authenticate.called is authenticates
    assert access.mock_calls == []


def test_an_invitation_is_counted_per_app_and_address_without_keeping_the_address(client):
    web = client(access=Mock(invite=Mock(return_value=Invited("user"))))
    for email in ("Ana@Example.com", "ana@example.com", "bo@example.com", "a\x00@example.com"):
        web.post("/invitations", json={"email": email})
    keys = [call.args[0].key for call in web.app.state.apps.throttle.call_args_list if call.args[0].key.startswith("invite:")]
    assert all(key.startswith("invite:billing:") and "@" not in key and "\x00" not in key for key in keys)
    assert keys[0] == keys[1] and len(set(keys)) == 3
