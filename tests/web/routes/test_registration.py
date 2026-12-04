import pytest

from app.modules.apps.contract import AppId, InUse, Invalid, Missing, Refused, Registered, Taken, TokenInvalid, Unreachable, Updated

BODY = {"name": "billing", "redirect_uris": ["https://billing.example.com/cb"], "roles": {"viewer": []}}


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(Registered(AppId("billing"), "s3"), '"client_secret":"s3"', id="credentials are shown once registered"),
        pytest.param(TokenInvalid(), "token is not valid", id="a bad registration token"),
        pytest.param(Invalid("No redirect."), "No redirect.", id="an invalid definition"),
        pytest.param(Taken(), "already taken", id="a taken name"),
        pytest.param(Unreachable(), "unavailable", id="a dependency down"),
    ],
)
def test_registering(client, result, shown):
    assert shown in client(register=result).post("/apps", json=BODY).text


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(Updated(), "", id="an accepted update has no body"),
        pytest.param(Missing(), "does not exist", id="an unknown app"),
        pytest.param(Invalid("Bad."), "Bad.", id="an invalid definition"),
        pytest.param(InUse("Still in use."), "Still in use.", id="something still in use"),
        pytest.param(Unreachable(), "unavailable", id="a dependency down"),
    ],
)
def test_updating(client, result, shown):
    assert shown in client(update=result).put("/apps/self", json=BODY).text


def test_an_unknown_field_in_a_definition_is_reported(client):
    assert "full_scope" in client().post("/apps", json=BODY | {"full_scope": True}).text


def test_an_update_changes_the_calling_app_whatever_the_body_names(client):
    web = client(update=Updated())
    web.put("/apps/self", json=BODY | {"name": "reports"})
    command = web.app.state.apps.update.call_args.args[0]
    assert (command.app, command.definition.name) == ("billing", "reports")


@pytest.mark.parametrize(
    "method, path",
    [pytest.param("POST", "/apps", id="registering"), pytest.param("PUT", "/apps/self", id="updating")],
)
def test_a_body_that_is_not_json_or_has_unknown_fields_is_explained(client, method, path):
    web = client()
    not_json = web.request(method, path, content="x", headers={"Content-Type": "text/plain"})
    unknown = web.request(method, path, json=BODY | {"role": {}})
    assert "detail" in not_json.json() and "Unknown fields: role" in unknown.text


def test_a_caller_is_identified_before_its_body_is_judged(client):
    page = client(authenticate=Refused()).put("/apps/self", json=BODY | {"role": {}})
    assert "not a registered, enabled app" in page.text
