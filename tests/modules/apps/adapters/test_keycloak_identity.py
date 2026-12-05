from unittest.mock import Mock

import pytest

from app.kernel.errors import Unavailable
from app.modules.apps.adapters.keycloak_identity import KeycloakIdentity
from app.modules.apps.domain.errors import NameTaken
from tests.modules.apps.builders import a_branding, a_definition, a_logo


def response(status=200, body=None, location=""):
    return Mock(status_code=status, json=Mock(return_value=body), headers={"Location": location})


def an_admin(fail_on=None):
    def request(method, path, **options):
        if fail_on and path.endswith(fail_on):
            raise Unavailable()
        if (method, path) == ("POST", "/clients"):
            return response(201, location="http://kc/admin/realms/r/clients/uuid-1")
        bodies = {"/service-account-user": {"id": "account"}, "/client-secret": {"value": "secret"}}
        for suffix, body in bodies.items():
            if path.endswith(suffix):
                return response(body=body)
        return response(body={})

    return Mock(request=Mock(side_effect=request))


def sent(admin, method, path):
    return [call.kwargs.get("json") for call in admin.request.call_args_list if call.args == (method, path)]


UNBRANDED = {"doorman.brand.title": "", "doorman.brand.logo": "", "doorman.brand.accent": "", "doorman.brand.welcome": ""}


def test_a_new_client_cannot_see_other_apps_roles_and_uses_pkce():
    admin = an_admin()
    credentials = KeycloakIdentity(admin).create(a_definition(home_url="https://billing.example.com/"))
    client = sent(admin, "POST", "/clients")[0]
    assert (client["fullScopeAllowed"], client["publicClient"], client["directAccessGrantsEnabled"]) == (False, False, False)
    assert (client["implicitFlowEnabled"], client["serviceAccountsEnabled"], client["standardFlowEnabled"]) == (False, True, True)
    assert client["attributes"] == {
        "pkce.code.challenge.method": "S256",
        "access.token.lifespan": "300",
        "post.logout.redirect.uris": "+",
        **UNBRANDED,
    }
    assert client["redirectUris"] == ["https://billing.example.com/callback", "https://billing.example.com/"]
    assert [m["config"].get("included.client.audience") or m["config"]["included.custom.audience"] for m in client["protocolMappers"]] == [
        "billing",
        "doorman-api",
    ]
    assert [body["name"] for body in sent(admin, "POST", "/clients/uuid-1/roles")] == ["member", "viewer", "editor"]
    assert (credentials.client_uuid, credentials.service_account_id, credentials.secret) == ("uuid-1", "account", "secret")


def test_a_new_client_is_enabled_only_once_its_member_role_exists():
    """Until then the members-only policy, which picks clients by that role, would not cover it."""
    admin = an_admin()
    KeycloakIdentity(admin).create(a_definition())
    steps = [(call.args, (call.kwargs.get("json") or {})) for call in admin.request.call_args_list if call.args[0] in ("POST", "PUT")]
    assert steps[0][0] == ("POST", "/clients") and steps[0][1]["enabled"] is False
    member = steps.index((("POST", "/clients/uuid-1/roles"), {"name": "member"}))
    enabled = [index for index, (args, body) in enumerate(steps) if args == ("PUT", "/clients/uuid-1") and body.get("enabled") is True]
    assert enabled and enabled[0] > member


def test_a_client_that_cannot_be_finished_is_removed():
    admin = an_admin(fail_on="/client-secret")
    with pytest.raises(Unavailable):
        KeycloakIdentity(admin).create(a_definition())
    assert sent(admin, "DELETE", "/clients/uuid-1") == [None]


def test_a_conflicting_client_is_a_taken_name():
    admin = Mock(request=Mock(return_value=response(409)))
    with pytest.raises(NameTaken):
        KeycloakIdentity(admin).create(a_definition())


def test_an_update_keeps_other_client_settings_and_drops_removed_roles():
    def request(method, path, **options):
        if (method, path) == ("GET", "/clients/c/roles"):
            return response(body=[{"name": "member"}, {"name": "viewer"}, {"name": "old"}])
        return response(body={"clientId": "billing", "attributes": {"login_theme": "billing"}})

    admin = Mock(request=Mock(side_effect=request))
    KeycloakIdentity(admin).update("c", a_definition())
    assert sent(admin, "PUT", "/clients/c")[0]["attributes"] == {"login_theme": "billing", "post.logout.redirect.uris": "+", **UNBRANDED}
    assert sent(admin, "DELETE", "/clients/c/roles/old") == [None]
    assert sent(admin, "DELETE", "/clients/c/roles/member") == []
    assert [body["name"] for body in sent(admin, "POST", "/clients/c/roles")] == ["viewer", "editor"]
    assert sent(admin, "PUT", "/clients/c")[0]["redirectUris"] == ["https://billing.example.com/callback"]


def test_an_update_lets_an_app_registered_before_sign_out_return_to_its_addresses():
    def request(method, path, **options):
        return response(body=[] if path.endswith("/roles") else {"clientId": "billing"})

    admin = Mock(request=Mock(side_effect=request))
    KeycloakIdentity(admin).update("c", a_definition())
    assert sent(admin, "PUT", "/clients/c")[0]["attributes"] == {"post.logout.redirect.uris": "+", **UNBRANDED}


def test_a_branded_client_carries_every_brand_attribute():
    admin = an_admin()
    KeycloakIdentity(admin).create(a_definition(branding=a_branding()))
    attributes = sent(admin, "POST", "/clients")[0]["attributes"]
    assert {key: value for key, value in attributes.items() if key.startswith("doorman.brand.")} == {
        "doorman.brand.title": "Billing",
        "doorman.brand.logo": a_logo(),
        "doorman.brand.accent": "#7e57c2",
        "doorman.brand.welcome": "Pay invoices and see your plan.",
    }


def test_an_update_that_drops_branding_clears_every_brand_attribute():
    def request(method, path, **options):
        if path.endswith("/roles"):
            return response(body=[])
        return response(body={"clientId": "billing", "attributes": {"doorman.brand.title": "Billing", "doorman.brand.logo": a_logo()}})

    admin = Mock(request=Mock(side_effect=request))
    KeycloakIdentity(admin).update("c", a_definition(branding=a_branding(logo="", welcome=None)))
    attributes = sent(admin, "PUT", "/clients/c")[0]["attributes"]
    assert {key: value for key, value in attributes.items() if key.startswith("doorman.brand.")} == {
        **UNBRANDED,
        "doorman.brand.title": "Billing",
        "doorman.brand.accent": "#7e57c2",
    }


def test_enabling_and_renewing_act_on_the_client():
    admin = Mock(request=Mock(return_value=response(body={"value": "next"})))
    identity = KeycloakIdentity(admin)
    identity.set_enabled("c", False)
    assert sent(admin, "PUT", "/clients/c")[0]["enabled"] is False
    assert identity.renew_secret("c") == "next"
    assert admin.request.call_args.args == ("POST", "/clients/c/client-secret")


@pytest.mark.parametrize(
    "status, users, held",
    [
        pytest.param(200, [{"id": "ana"}], {"editor"}, id="a role with a holder is held"),
        pytest.param(200, [], set(), id="a role without holders is free"),
        pytest.param(404, None, set(), id="a role that is gone is free"),
    ],
)
def test_held_roles(status, users, held):
    admin = Mock(request=Mock(return_value=response(status, users)))
    assert KeycloakIdentity(admin).held_roles("c", ["editor"]) == held
