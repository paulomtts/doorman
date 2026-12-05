import pytest

from app.modules.apps.contract import (
    Admitted,
    AppId,
    Branding,
    Definition,
    DefinitionRead,
    InUse,
    Invalid,
    Missing,
    ReadDefinition,
    Refused,
    Registered,
    Taken,
    TokenInvalid,
    Unreachable,
    Updated,
)

BODY = {"name": "billing", "redirect_uris": ["https://billing.example.com/cb"], "roles": {"viewer": []}}


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(Registered(AppId("billing"), "s3"), '"client_secret":"s3"', id="credentials are shown once registered"),
        pytest.param(
            TokenInvalid(), "token is invalid, used, expired, or issued for another name", id="a bad registration token says what it may be"
        ),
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
        pytest.param(Refused(), "not a registered, enabled app", id="an app disabled meanwhile"),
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


def test_an_update_carries_when_the_callers_token_was_issued(client):
    web = client(update=Updated(), authenticate=Admitted(AppId("billing"), 1_767_225_601))
    web.put("/apps/self", json=BODY)
    assert web.app.state.apps.update.call_args.args[0].issued_at == 1_767_225_601


@pytest.mark.parametrize(
    "method, path",
    [pytest.param("POST", "/apps", id="registering"), pytest.param("PUT", "/apps/self", id="updating")],
)
def test_a_body_that_is_not_json_or_has_unknown_fields_is_explained(client, method, path):
    web = client()
    not_json = web.request(method, path, content="x", headers={"Content-Type": "text/plain"})
    unknown = web.request(method, path, json=BODY | {"role": {}})
    assert "detail" in not_json.json() and "Unknown fields: role" in unknown.text


def test_branding_reaches_the_command(client):
    web = client(update=Updated())
    web.put("/apps/self", json=BODY | {"branding": {"title": "Billing", "accent": "#000000"}})
    assert web.app.state.apps.update.call_args.args[0].definition.branding == Branding(title="Billing", accent="#000000")


def test_an_unknown_branding_field_is_reported(client):
    page = client(update=Updated()).put("/apps/self", json=BODY | {"branding": {"title": "Billing", "colour": "#000000"}})
    assert (page.status_code, "Unknown fields: branding.colour" in page.text) == (422, True)


def test_a_caller_is_identified_before_its_body_is_judged(client):
    page = client(authenticate=Refused()).put("/apps/self", json=BODY | {"role": {}})
    assert "not a registered, enabled app" in page.text


STORED = Definition(
    "billing",
    ("https://billing.example.com/cb",),
    {"invoice": ("view", "edit")},
    {"viewer": ("invoice:view",)},
    "https://billing.example.com/",
)


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(
            DefinitionRead(STORED),
            '{"name":"billing","redirect_uris":["https://billing.example.com/cb"],"home_url":"https://billing.example.com/",'
            '"resource_types":{"invoice":["view","edit"]},"roles":{"viewer":["invoice:view"]},"branding":null}',
            id="the definition, in the shape it is sent",
        ),
        pytest.param(
            DefinitionRead(
                Definition("billing", ("https://billing.example.com/cb",), branding=Branding(title="Billing", accent="#000000"))
            ),
            '"branding":{"title":"Billing","logo":null,"accent":"#000000","welcome":null}}',
            id="branding is read back as it was sent",
        ),
        pytest.param(Missing(), "does not exist", id="an unknown app"),
        pytest.param(Refused(), "not a registered, enabled app", id="an app disabled meanwhile"),
    ],
)
def test_reading_the_definition(client, result, shown):
    assert shown in client(read_definition=result).get("/apps/self").text


def test_a_definition_is_read_for_the_calling_app_with_when_its_token_was_issued(client):
    web = client(read_definition=Missing(), authenticate=Admitted(AppId("billing"), 1_767_225_601))
    web.get("/apps/self")
    web.app.state.apps.read_definition.assert_called_once_with(ReadDefinition(AppId("billing"), 1_767_225_601))


def test_reading_the_definition_is_counted_with_changes(client):
    web = client(read_definition=Missing())
    web.get("/apps/self")
    counted = {(call.args[0].key.split(":")[0], call.args[0].limit) for call in web.app.state.apps.throttle.call_args_list}
    assert counted == {("ip", 1200), ("app", 600)}
