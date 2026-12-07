from unittest.mock import Mock, call

import pytest
from fastapi.testclient import TestClient

from app.modules.access.contract import Denied, Done
from app.modules.apps.contract import GiveBack, Limited, Passed, Refused, Unreachable


@pytest.mark.parametrize(
    "answers, method, path, shown",
    [
        pytest.param(dict(authenticate=Refused()), "put", "/resources/invoice/1", "not a registered, enabled app", id="a refused app"),
        pytest.param(dict(authenticate=Unreachable()), "put", "/resources/invoice/1", "unavailable", id="unreachable keys for an app"),
        pytest.param(dict(throttle=Limited(60)), "put", "/resources/invoice/1", "Too many requests", id="too many requests"),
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
        pytest.param("/apps", id="registration, after its address is counted"),
    ],
)
def test_a_request_without_a_token_is_turned_away(client, path):
    page = client().post(path, headers={"Authorization": ""}, json={"email": "a@example.com", "name": "billing"})
    assert "A bearer token is required" in page.text


def limits_only(prefix):
    return lambda command: Limited(60) if command.key.startswith(prefix) else Passed()


@pytest.mark.parametrize(
    "prefix, allowed, method, path, authenticates",
    [
        pytest.param("ip:", 1200, "put", "/resources/invoice/1", False, id="an address, before its token is read"),
        pytest.param("app:billing", 600, "put", "/resources/invoice/1", True, id="one app"),
        pytest.param("operator:", 600, "post", "/registration-tokens", False, id="operator requests from an address"),
        pytest.param("register:", 10, "post", "/apps", False, id="registrations from an address"),
        pytest.param("check-ip:", 1200, "post", "/check", False, id="checks from an address, before the token is read"),
        pytest.param("check-app:billing", 600, "post", "/check", True, id="checks by one app"),
        pytest.param("list-ip:", 1200, "get", "/members", False, id="listings from an address, before the token is read"),
        pytest.param("list-app:billing", 10, "get", "/grants", True, id="listings by one app"),
        pytest.param("logs-ip:", 600, "post", "/logs", False, id="log pushes from an address, before the token is read"),
        pytest.param("logs-app:billing", 300, "post", "/logs", True, id="log pushes by one app"),
        pytest.param("credits-ip:", 12000, "post", "/credits/take", False, id="credit calls from an address, before the token is read"),
        pytest.param("credits-app:billing", 6000, "post", "/credits/take", True, id="credit calls by one app"),
    ],
)
def test_each_kind_of_caller_has_its_own_limit(client, prefix, allowed, method, path, authenticates):
    access = Mock()
    web = client(access=access)
    apps = web.app.state.apps
    apps.throttle.return_value, apps.throttle.side_effect = None, limits_only(prefix)
    page = web.request(method.upper(), path, json=BODIES.get(path))
    assert "Too many requests" in page.text
    assert [call.args[0].limit for call in apps.throttle.call_args_list if call.args[0].key.startswith(prefix)] == [allowed]
    assert apps.authenticate.called is authenticates
    assert access.mock_calls == []


BODIES = {
    "/registration-tokens": {"name": "billing"},
    "/apps": {"name": "billing", "redirect_uris": []},
    "/invitations": {"email": "Ana@Example.com"},
    "/credits/take": {"amounts": {"ai": 1}},
    "/check": {
        "user_id": "00000000-0000-0000-0000-00000000000a",
        "permission": "invoice:view",
        "resource_type": "invoice",
        "resource_id": "1",
    },
}


@pytest.mark.parametrize(
    "path",
    [pytest.param("/check", id="a permission check"), pytest.param("/resources/invoice/1", id="a change")],
)
def test_checks_and_changes_are_counted_apart(client, path):
    web = client(access=Mock(check=Mock(return_value=Denied()), register_resource=Mock(return_value=Done())))
    web.request("POST" if path == "/check" else "PUT", path, json=BODIES.get(path))
    keys = {call.args[0].key.split(":")[0] for call in web.app.state.apps.throttle.call_args_list}
    assert keys == ({"check-ip", "check-app"} if path == "/check" else {"ip", "app"})


def test_a_limited_caller_is_told_when_to_come_back(client):
    page = client(throttle=Limited(86390)).post("/invitations", json={"email": "a@example.com"})
    assert page.headers["Retry-After"] == "86390"


def test_a_registration_without_a_token_is_counted_before_it_is_turned_away(client):
    web = client()
    page = web.post("/apps", headers={"Authorization": ""}, json=BODIES["/apps"])
    keys = [call.args[0].key.split(":")[0] for call in web.app.state.apps.throttle.call_args_list]
    assert ("A bearer token is required" in page.text, keys) == (True, ["register"])


@pytest.mark.parametrize(
    "failing",
    [pytest.param("throttle", id="counting"), pytest.param("authenticate", id="reading the app")],
)
def test_a_failure_no_controller_reports_is_an_error_and_nothing_runs(client, failing):
    access = Mock()
    web = client(access=access)
    getattr(web.app.state.apps, failing).side_effect = RuntimeError("the database is down")
    page = TestClient(web.app, raise_server_exceptions=False, headers=web.headers).put("/resources/invoice/1")
    assert (page.text, access.mock_calls) == ("Internal Server Error", [])


@pytest.mark.parametrize(
    "path, shown",
    [
        pytest.param("/docs", "swagger", id="the interactive description"),
        pytest.param("/redoc", "redoc", id="the reference"),
        pytest.param("/openapi.json", '"openapi"', id="the machine-readable description"),
    ],
)
def test_the_api_description_is_open_and_counted_nowhere(client, path, shown):
    web = client()
    page = web.get(path, headers={"Authorization": ""})
    assert shown in page.text.lower()
    assert (web.app.state.apps.throttle.called, web.app.state.apps.authenticate.called) == (False, False)


def test_a_list_call_the_address_refuses_gives_back_what_the_app_counted(client):
    """The door counted one; the other two entries pass the app's limit, then the address's refuses: the app's two are
    given back, so a refused call costs the app nothing more."""
    web = client()
    web.app.state.apps.throttle.side_effect = lambda counted: (
        Limited(30) if counted.key.startswith("ip:") and counted.amount > 1 else Passed(120)
    )
    shown = web.post("/resources/invoice/delete", json={"ids": ["1", "2", "3"]})
    assert shown.status_code == 429
    assert web.app.state.apps.give_back.call_args_list == [call(GiveBack("app:billing", 120))] * 2
    assert web.app.state.access.mock_calls == []


def test_a_list_call_the_app_refuses_gives_nothing_back(client):
    web = client()
    web.app.state.apps.throttle.side_effect = lambda counted: (
        Limited(30) if counted.key.startswith("app:") and counted.amount > 1 else Passed(120)
    )
    assert web.post("/resources/invoice/delete", json={"ids": ["1", "2", "3"]}).status_code == 429
    web.app.state.apps.give_back.assert_not_called()
