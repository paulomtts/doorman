"""The app's own token: fetched once, kept until shortly before it expires, and renewed once after a cut-off."""

import httpx
import pytest
from conftest import DEFINITION, DOORMAN, REALM, USER

from doorman_client import Doorman, DoormanError, Operator

CUT_OFF = {"detail": "The caller's token was issued before the app's last cut-off: fetch a new token."}
REFUSED = {"detail": "The caller is not a registered, enabled app."}


class Clock:
    def __init__(self, monkeypatch):
        self.now = 5000.0
        monkeypatch.setattr("doorman_client.transport.time.monotonic", lambda: self.now)
        monkeypatch.setattr("doorman_client.transport.time.time", lambda: 1_800_000_000.25)


async def test_one_token_serves_many_calls(doorman, server):
    for _ in range(3):
        await doorman.items.register("invoice", "7")
    assert len(server.to_keycloak("/token")) == 1
    assert server.to_keycloak("/token")[0].form == {
        "grant_type": "client_credentials",
        "client_id": "billing",
        "client_secret": "app-secret-value-1234",
    }


async def test_a_token_is_renewed_before_it_expires(doorman, server, monkeypatch):
    clock = Clock(monkeypatch)
    await doorman.items.register("invoice", "7")
    clock.now += 300 - 31
    await doorman.items.register("invoice", "7")
    clock.now += 2
    await doorman.items.register("invoice", "7")
    assert [r.headers["authorization"] for r in server.to_doorman()] == ["Bearer app-token-1"] * 2 + ["Bearer app-token-2"]


async def test_a_short_lived_token_is_kept_for_half_its_life(doorman, server, monkeypatch):
    clock = Clock(monkeypatch)
    server.expires_in = 20
    await doorman.items.register("invoice", "7")
    clock.now += 11
    await doorman.items.register("invoice", "7")
    assert len(server.to_keycloak("/token")) == 2


@pytest.mark.parametrize(
    "first",
    [
        pytest.param(httpx.Response(401, json=REFUSED), id="refused at the door"),
        pytest.param(httpx.Response(422, json=CUT_OFF), id="refused as it is written"),
    ],
)
async def test_after_a_cut_off_the_call_is_made_once_more_on_a_token_from_a_later_second(doorman, server, no_wait, monkeypatch, first):
    Clock(monkeypatch)
    server.on("POST", "/invitations", [first, httpx.Response(200, json={"user_id": USER})])
    assert await doorman.members.invite("ana@example.com") == USER
    assert [r.headers["authorization"] for r in server.to_doorman()] == ["Bearer app-token-1", "Bearer app-token-2"]
    assert no_wait == [pytest.approx(0.8)]


async def test_a_second_refusal_is_final(doorman, server):
    server.on("PUT", "/resources/invoice/7", httpx.Response(401, json=REFUSED))
    with pytest.raises(DoormanError) as refused:
        await doorman.items.register("invoice", "7")
    assert (refused.value.status, refused.value.detail) == (401, REFUSED["detail"])
    assert len(server.to_doorman()) == 2


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(httpx.Response(503, json={"detail": "A dependency is unavailable."}), id="unavailable"),
        pytest.param(httpx.Response(422, json={"detail": "The app has no such role."}), id="another refusal"),
        pytest.param(httpx.Response(500), id="a server error"),
        pytest.param(
            httpx.Response(422, json={"detail": f"{CUT_OFF['detail']} The call stopped part-way: some of its changes may have been made."}),
            id="a cut-off that stopped a call with lists part-way",
        ),
    ],
)
async def test_nothing_else_is_tried_again(doorman, server, answer):
    server.on("POST", "/invitations", answer)
    with pytest.raises(DoormanError):
        await doorman.members.invite("ana@example.com")
    assert len(server.to_doorman()) == 1


async def test_a_call_that_may_have_reached_doorman_is_not_sent_again(doorman, server):
    def timeout(request):
        raise httpx.ReadTimeout("slow")

    server.on("POST", "/invitations", timeout)
    with pytest.raises(DoormanError) as failed:
        await doorman.members.invite("ana@example.com")
    assert (failed.value.status, len(server.to_doorman())) == (None, 1)


async def test_wrong_credentials_say_so_without_the_secret(doorman, server):
    server.on(
        "POST",
        "/realms/doorman/protocol/openid-connect/token",
        httpx.Response(401, json={"error": "invalid_client", "error_description": "Invalid client or Invalid client credentials"}),
    )
    with pytest.raises(DoormanError) as refused:
        await doorman.items.register("invoice", "7")
    assert refused.value.status == 401
    assert "invalid_client" in str(refused.value)
    assert "app-secret-value-1234" not in str(refused.value) + repr(refused.value)
    assert server.to_doorman() == []


async def test_without_a_secret_an_app_call_says_what_to_do(server, no_wait):
    unregistered = Doorman(DEFINITION, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())
    with pytest.raises(DoormanError, match="DOORMAN_CLIENT_SECRET"):
        await unregistered.items.register("invoice", "7")


async def test_a_429_carries_when_to_try_again(doorman, server):
    server.on("GET", "/members", httpx.Response(429, json={"detail": "Too many requests."}, headers={"Retry-After": "12"}))
    with pytest.raises(DoormanError) as limited:
        await doorman.members.list()
    assert (limited.value.status, limited.value.retry_after) == (429, 12.0)


async def test_a_validation_error_is_one_readable_detail(doorman, server):
    problems = [{"loc": ["body", "email"], "msg": "String should have at most 254 characters", "type": "string_too_long"}]
    server.on("POST", "/invitations", httpx.Response(422, json={"detail": problems}))
    with pytest.raises(DoormanError) as refused:
        await doorman.members.invite("x" * 300)
    assert refused.value.detail == "body.email: String should have at most 254 characters"


async def test_the_operator_token_is_kept_and_renewed(operator, server, monkeypatch):
    clock = Clock(monkeypatch)
    for path in ("/apps/billing/disable", "/apps/billing/enable"):
        server.on("POST", path, httpx.Response(200, json={"enabled": path.endswith("enable")}))
    await operator.disable("billing")
    await operator.enable("billing")
    clock.now += 300
    await operator.enable("billing")
    assert len(server.to_keycloak("/token")) == 2


async def test_an_operator_given_a_token_signs_in_with_nothing_else(server):
    server.on("POST", "/apps/billing/disable", httpx.Response(200, json={"enabled": False}))
    given = Operator(token="operator-token", doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())
    await given.disable("billing")
    assert (server.to_doorman()[-1].headers["authorization"], server.to_keycloak("/token")) == ("Bearer operator-token", [])


async def test_an_operator_without_credentials_says_what_to_do(server):
    with pytest.raises(DoormanError, match="DOORMAN_OPERATOR_PASSWORD"):
        await Operator(doorman_url=DOORMAN, realm_url=REALM, transport=server.transport()).disable("billing")


async def test_an_operator_refused_by_keycloak_is_told_without_the_password(operator, server):
    server.on(
        "POST",
        "/realms/doorman/protocol/openid-connect/token",
        httpx.Response(401, json={"error": "invalid_grant", "error_description": "Invalid user credentials"}),
    )
    with pytest.raises(DoormanError) as refused:
        await operator.issue_token("billing")
    assert "operator-password-5678" not in str(refused.value) + repr(refused.value)
