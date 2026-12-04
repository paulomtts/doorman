from datetime import timedelta
from unittest.mock import Mock

import httpx
import pytest

from app.kernel.errors import Unavailable
from app.modules.access.adapters.keycloak_directory import KeycloakDirectory
from app.modules.access.domain.errors import AddressUnavailable
from app.platform.keycloak import KeycloakAdmin
from tests.modules.access.builders import ANA, NOW, a_catalog


def response(body=None, status=200, location=""):
    return Mock(status_code=status, json=Mock(return_value=body), headers={"Location": location})


def an_admin(account=None, roles=("member",), status=200):
    def request(method, path, **options):
        if path == f"/users/{ANA}":
            return response(account or {"enabled": True, "emailVerified": True}, status)
        if "/role-mappings/" in path:
            return response([{"name": role} for role in roles])
        if "/clients/uuid/roles/" in path:
            return response({"id": "r-id", "name": path.rsplit("/", 1)[-1], "extra": 1})
        return response([], location="http://kc/users/new-id")

    return Mock(request=Mock(side_effect=request))


def a_clock(*moments):
    return Mock(now=Mock(side_effect=moments))


@pytest.mark.parametrize(
    "account, activated",
    [
        pytest.param({"enabled": True, "emailVerified": True}, True, id="verified with no pending password is active"),
        pytest.param({"enabled": True, "emailVerified": False}, False, id="unverified is unfinished"),
        pytest.param({"enabled": True, "emailVerified": True, "requiredActions": ["UPDATE_PASSWORD"]}, False, id="a pending password"),
    ],
)
def test_an_account_becomes_a_person_with_this_apps_roles(account, activated):
    person = KeycloakDirectory(an_admin(account), a_clock(NOW)).person(a_catalog(), ANA)
    assert (person.enabled, person.activated, person.roles) == (True, activated, {"member"})


def test_a_missing_account_is_nobody():
    assert KeycloakDirectory(an_admin(status=404), a_clock(NOW)).person(a_catalog(), ANA) is None


def test_a_stale_answer_is_reused_for_30_seconds_and_dropped_on_a_role_change():
    admin = an_admin()
    clock = a_clock(NOW, NOW + timedelta(seconds=29), NOW + timedelta(seconds=31), NOW + timedelta(seconds=31), NOW + timedelta(seconds=32))
    directory = KeycloakDirectory(admin, clock)
    counts = []
    for _ in range(3):
        directory.person(a_catalog(), ANA, fresh=False)
        counts.append(admin.request.call_count)
    directory.add_roles(a_catalog(), ANA, ["editor"])
    before = admin.request.call_count
    directory.person(a_catalog(), ANA, fresh=False)
    assert (counts, admin.request.call_count - before) == ([2, 2, 4], 2)


def test_adding_and_removing_roles_send_only_id_and_name():
    admin = an_admin()
    directory = KeycloakDirectory(admin, a_clock(NOW))
    directory.add_roles(a_catalog(), ANA, ["editor"])
    directory.remove_roles(a_catalog(), ANA, ["editor"])
    directory.remove_roles(a_catalog(), ANA, [])
    changes = [(c.args[0], c.kwargs["json"]) for c in admin.request.call_args_list if c.args[0] != "GET"]
    assert changes == [("POST", [{"id": "r-id", "name": "editor"}]), ("DELETE", [{"id": "r-id", "name": "editor"}])]


@pytest.mark.parametrize(
    "home_url, params",
    [
        pytest.param(
            "https://billing.example.com/",
            {"lifespan": 259200, "client_id": "billing", "redirect_uri": "https://billing.example.com/"},
            id="with a home address the person returns to the app",
        ),
        pytest.param(None, {"lifespan": 259200}, id="without one the person stays on the identity pages"),
    ],
)
def test_the_setup_link_lasts_three_days(home_url, params):
    admin = an_admin()
    KeycloakDirectory(admin, a_clock()).send_setup(a_catalog(home_url=home_url), ANA)
    assert admin.request.call_args.kwargs["params"] == params


def test_creating_and_finding_return_the_user_id():
    admin = an_admin()
    directory = KeycloakDirectory(admin, a_clock())
    assert (directory.create("a@example.com"), directory.find("a@example.com")) == ("new-id", None)
    created = admin.request.call_args_list[0].kwargs["json"]
    assert created["requiredActions"] == ["UPDATE_PASSWORD", "VERIFY_EMAIL"]


def test_a_concurrently_created_account_is_found():
    answers = [response(status=409), response([{"id": "theirs"}])]
    admin = Mock(request=Mock(side_effect=answers))
    assert KeycloakDirectory(admin, a_clock()).create("a@example.com") == "theirs"


def test_roles_are_read_and_changed_only_under_this_apps_client():
    admin = an_admin()
    directory = KeycloakDirectory(admin, a_clock(NOW))
    directory.person(a_catalog(), ANA)
    directory.add_roles(a_catalog(), ANA, ["editor"])
    mappings = [call.args[1] for call in admin.request.call_args_list if "/role-mappings/" in call.args[1]]
    assert mappings == [f"/users/{ANA}/role-mappings/clients/uuid"] * 2


def test_an_address_held_only_as_a_sign_in_name_cannot_be_invited():
    admin = Mock(request=Mock(side_effect=[response(status=409), response([])]))
    with pytest.raises(AddressUnavailable):
        KeycloakDirectory(admin, a_clock()).create("a@example.com")


@pytest.mark.parametrize(
    "handle",
    [
        pytest.param(lambda request: httpx.Response(500), id="an error status"),
        pytest.param(lambda request: httpx.Response(403), id="a forbidden call"),
        pytest.param(None, id="no connection"),
    ],
)
def test_an_identity_system_that_fails_is_never_read_as_an_answer(handle):
    def respond(request):
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
        if handle is None:
            raise httpx.ConnectError("down")
        return handle(request)

    http = httpx.Client(transport=httpx.MockTransport(respond))
    admin = KeycloakAdmin(http, "http://kc", "realm", "doorman-service", "secret")
    with pytest.raises(Unavailable):
        KeycloakDirectory(admin, a_clock(NOW)).person(a_catalog(), ANA)


def test_a_failing_call_is_logged_with_its_cause_and_without_credentials(caplog):
    def respond(request):
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t0ken-value", "expires_in": 300})
        return httpx.Response(403)

    http = httpx.Client(transport=httpx.MockTransport(respond))
    admin = KeycloakAdmin(http, "http://kc", "realm", "doorman-service", "s3cret-value")
    with pytest.raises(Unavailable):
        KeycloakDirectory(admin, a_clock(NOW)).person(a_catalog(), ANA)
    ours = "".join(record.getMessage() for record in caplog.records if record.name.startswith("app."))
    assert "403" in ours and "t0ken-value" not in ours and "s3cret-value" not in ours
