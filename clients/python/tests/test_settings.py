"""Settings come from the environment, then from `.env`, then from defaults; secrets show nowhere."""

import asyncio
import base64

import httpx
import pytest
from conftest import DEFINITION, DOORMAN, PASSWORD, REALM, SECRET, USER

from doorman_client import Branding, Definition, Doorman, DoormanError, Operator, Registration, RegistrationToken

PNG = b"\x89PNG\r\n\x1a\n" + bytes(16)
PNG_URI = "data:image/png;base64," + base64.b64encode(PNG).decode()


def test_defaults_are_the_local_stack():
    doorman = Doorman(DEFINITION)
    assert (doorman.client_id, doorman.doorman_url, doorman.realm_url) == (
        "billing",
        "http://localhost:8000",
        "http://localhost:8080/realms/doorman",
    )


def test_the_environment_wins_over_env_and_env_over_defaults(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text('DOORMAN_URL="http://from-file:8000/"\nDOORMAN_REALM_URL=http://kc/realms/doorman\n')
    monkeypatch.setenv("DOORMAN_URL", "http://from-env:8000")
    doorman = Doorman(DEFINITION)
    assert (doorman.doorman_url, doorman.realm_url) == ("http://from-env:8000", "http://kc/realms/doorman")


def test_arguments_win_over_everything(monkeypatch):
    monkeypatch.setenv("DOORMAN_CLIENT_ID", "other")
    assert Doorman(DEFINITION, client_id="mine").client_id == "mine"
    assert Doorman(DEFINITION).client_id == "other"


def test_an_app_without_a_definition_names_itself():
    with pytest.raises(ValueError, match="client_id"):
        Doorman()


def test_no_secret_shows_in_reprs():
    shown = " ".join(
        repr(thing)
        for thing in (
            Doorman(DEFINITION, client_secret=SECRET),
            Operator("ops", PASSWORD),
            Operator(token="operator-token-1"),
            Registration("billing", SECRET),
            RegistrationToken("billing", "one-time-token-1", None),
        )
    )
    assert all(secret not in shown for secret in (SECRET, PASSWORD, "operator-token-1", "one-time-token-1"))


def test_a_definition_compares_as_doorman_stores_it():
    stored = Definition.from_json(
        {
            "name": "billing",
            "redirect_uris": ["https://billing.example.com/callback"],
            "home_url": None,
            "resource_types": {"invoice": ["edit", "view"]},
            "roles": {"editor": ["invoice:edit", "invoice:view"], "viewer": ["invoice:view"]},
        }
    )
    assert stored == DEFINITION


@pytest.mark.parametrize(
    "logo, uri",
    [
        pytest.param(PNG, PNG_URI, id="bytes"),
        pytest.param(b"\xff\xd8\xff\xe0" + bytes(4), "data:image/jpeg;base64,/9j/4AAAAAA=", id="JPEG bytes"),
        pytest.param(PNG_URI, PNG_URI, id="a data URI is kept as it is"),
    ],
)
def test_a_logo_becomes_a_data_uri(logo, uri):
    assert Branding(logo=logo).logo == uri


def test_a_logo_can_be_a_file(tmp_path):
    (tmp_path / "logo.png").write_bytes(PNG)
    assert Branding(logo=tmp_path / "logo.png").logo == Branding(logo=str(tmp_path / "logo.png")).logo == PNG_URI


def test_a_missing_logo_file_names_the_folder_it_is_read_from(tmp_path):
    with pytest.raises(ValueError, match="working directory") as refused:
        Branding(logo="static/logo.png")
    assert "static/logo.png" in str(refused.value)
    assert str(tmp_path) in str(refused.value)


def test_a_logo_that_is_no_known_image_is_refused():
    with pytest.raises(ValueError, match="PNG, JPEG or WebP"):
        Branding(logo=b"<svg xmlns='http://www.w3.org/2000/svg'/>")


def test_branding_is_sent_read_back_and_compared():
    branded = Definition(
        name="billing", redirect_uris=["https://billing.example.com/callback"], branding=Branding("Billing", PNG, "#7e57c2")
    )
    body = branded.to_json()
    assert body["branding"] == {"title": "Billing", "logo": PNG_URI, "accent": "#7e57c2", "welcome": None}
    assert Definition.from_json(body) == branded
    assert Definition.from_json(body | {"branding": None}) != branded


def test_empty_branding_is_no_branding_and_is_not_sent():
    plain = Definition(name="billing", branding=Branding())
    assert (plain.branding, "branding" in plain.to_json()) == (None, False)
    assert Definition.from_json({"name": "billing", "branding": None}) == Definition(name="billing")


async def test_registering_from_code_keeps_the_secret_for_later_calls(server, no_wait):
    doorman = Doorman(DEFINITION, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())
    server.on("POST", "/apps", httpx.Response(201, json={"client_id": "billing", "client_secret": "fresh"}))
    await doorman.register("one-time")
    await doorman.members.add_role(USER, "viewer")
    assert server.to_keycloak("/token")[0].form["client_secret"] == "fresh"


async def test_a_doorman_that_holds_a_secret_will_not_register_again(doorman, server):
    with pytest.raises(DoormanError, match="already"):
        await doorman.register("one-time")
    assert server.sent == []


async def test_starting_warns_when_the_definition_differs(doorman, server, caplog):
    server.on("GET", "/apps/self", httpx.Response(200, json=DEFINITION.to_json() | {"roles": {}}))
    async with doorman:
        pass
    assert "differs" in caplog.text


async def test_starting_says_nothing_when_they_match_and_never_fails(doorman, server, caplog):
    server.on("GET", "/apps/self", [httpx.Response(200, json=DEFINITION.to_json()), httpx.Response(503)])
    async with doorman:
        pass
    assert caplog.text == ""
    async with doorman:
        pass
    assert "could not compare" in caplog.text


def test_one_doorman_works_from_several_event_loops(server, no_wait):
    """A script or a synchronous framework may call `asyncio.run` once per request with one shared `Doorman`."""
    doorman = Doorman(DEFINITION, client_secret=SECRET, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())
    for _ in range(2):
        asyncio.run(doorman.items.register("invoice", "7"))
    assert len(server.to_doorman()) == 2
