import json
import logging

import httpx
import jwt
import pytest
from conftest import DEFINITION, DOORMAN, JWK, OTHER_KEY, REALM, SECRET, USER, a_token

from doorman_client import Doorman, DoormanError, JsonFormatter, NoAccess, NotAllowed, Principal, Unauthenticated


async def test_a_valid_token_gives_the_user_and_this_apps_roles(doorman):
    principal = await doorman.verify(a_token())
    assert (principal.user_id, principal.roles) == (USER, {"member"})


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(a_token(exp=1), id="expired"),
        pytest.param(a_token(key=OTHER_KEY), id="signed with another key"),
        pytest.param(a_token(kid="unknown"), id="an unknown key id"),
        pytest.param(a_token(aud=["reports"]), id="made for another app"),
        pytest.param(a_token(iss="https://evil.example.com"), id="from another issuer"),
        pytest.param(a_token(typ="ID"), id="an ID token"),
        pytest.param(a_token(azp="doorman-operator"), id="issued to another client"),
        pytest.param(a_token(azp=None), id="issued to nobody named"),
        pytest.param(a_token(exp=None), id="without an expiry"),
        pytest.param(jwt.encode({"sub": "ana"}, "k" * 32, algorithm="HS256", headers={"kid": "k1"}), id="a shared-secret signature"),
        pytest.param("not-a-token", id="garbage"),
    ],
)
async def test_a_token_that_is_not_ours_is_refused(doorman, token):
    with pytest.raises(Unauthenticated) as refused:
        await doorman.verify(token)
    assert (refused.value.status, token in str(refused.value)) == (401, False)


@pytest.mark.parametrize(
    "access",
    [
        pytest.param({}, id="no roles anywhere"),
        pytest.param({"reports": {"roles": ["member"]}}, id="a member of another app only"),
        pytest.param({"billing": {"roles": ["viewer"]}}, id="a leftover role without membership"),
    ],
)
async def test_a_person_without_a_role_here_is_refused(doorman, access):
    with pytest.raises(NoAccess) as refused:
        await doorman.verify(a_token(resource_access=access))
    assert refused.value.status == 403


async def test_a_key_id_that_is_not_text_is_refused_by_both_checks(doorman, monkeypatch):
    """Today's PyJWT refuses such a header itself; one that did not would have the key lookup raise `TypeError`."""
    monkeypatch.setattr("doorman_client.keys.jwt.get_unverified_header", lambda token: {"alg": "RS256", "kid": ["k1"]})
    with pytest.raises(Unauthenticated):
        await doorman.verify(a_token())
    with pytest.raises(Unauthenticated):
        await doorman.deliveries.verify({"Authorization": f"Bearer {a_token()}"}, "{}")


async def test_forged_key_ids_do_not_refetch_the_keys_every_time(doorman, server):
    for number in range(5):
        with pytest.raises(Unauthenticated):
            await doorman.verify(a_token(kid=f"forged-{number}"))
    assert len(server.to_keycloak("/certs")) == 1


async def test_the_issuer_is_what_the_realm_publishes(server, no_wait):
    """The realm may be reached by an inner address while tokens name the public one."""
    server.on("GET", "/realms/doorman/.well-known/openid-configuration", httpx.Response(200, json={"issuer": REALM}))
    inner = Doorman(
        DEFINITION, client_secret=SECRET, doorman_url=DOORMAN, realm_url="http://keycloak:8080/realms/doorman", transport=server.transport()
    )
    assert (await inner.verify(a_token())).user_id == USER


async def test_an_issuer_given_wins_over_the_published_one(server, no_wait):
    given = Doorman(
        DEFINITION, client_secret=SECRET, doorman_url=DOORMAN, realm_url=REALM, issuer="https://other", transport=server.transport()
    )
    with pytest.raises(Unauthenticated):
        await given.verify(a_token())


@pytest.mark.parametrize(
    "answer, raised",
    [
        pytest.param(httpx.Response(200, json={"allowed": True}), None, id="allowed"),
        pytest.param(httpx.Response(200, json={"allowed": False}), NotAllowed, id="not allowed"),
        pytest.param(httpx.Response(422, json={"detail": "The item is not registered."}), NotAllowed, id="an unknown item"),
        pytest.param(httpx.Response(503, json={"detail": "A dependency is unavailable."}), DoormanError, id="doorman down"),
    ],
)
async def test_require_verifies_then_asks(doorman, server, answer, raised):
    server.on("POST", "/check", answer)
    if raised is None:
        assert (await doorman.require(a_token(), "invoice:view", "7")).user_id == USER
    else:
        with pytest.raises(raised) as caught:
            await doorman.require(a_token(), "invoice:view", "7")
        assert type(caught.value) is raised
    assert server.to_doorman()[-1].json == {"user_id": USER, "permission": "invoice:view", "resource_type": "invoice", "resource_id": "7"}


@pytest.mark.parametrize(
    "answer, raised",
    [
        pytest.param(httpx.Response(200, json={"allowed": True}), None, id="allowed"),
        pytest.param(httpx.Response(200, json={"allowed": False}), NotAllowed, id="not allowed"),
        pytest.param(httpx.Response(422, json={"detail": "The item is not registered."}), NotAllowed, id="an unknown item"),
    ],
)
async def test_require_takes_a_person_already_signed_in_and_only_asks(doorman, server, answer, raised):
    server.on("POST", "/check", answer)
    person = Principal(USER, frozenset({"member"}), {})
    if raised is None:
        assert await doorman.require(person, "invoice:view", "7") is person
    else:
        with pytest.raises(raised):
            await doorman.require(person, "invoice:view", "7")
    assert (server.to_keycloak("/certs"), len(server.to_doorman())) == ([], 1)


async def test_require_asks_nothing_for_a_bad_token(doorman, server):
    with pytest.raises(Unauthenticated):
        await doorman.require("junk", "invoice:view", "7")
    assert server.to_doorman() == []


async def test_require_given_a_user_id_says_it_takes_a_token_or_a_principal_and_points_to_can(doorman, server):
    with pytest.raises(Unauthenticated) as caught:
        await doorman.require(USER, "invoice:view", "7")
    assert caught.value.status == 401
    assert "token or a Principal" in caught.value.detail
    assert "can" in caught.value.detail
    assert (server.to_keycloak("/certs"), server.to_doorman()) == ([], [])


async def test_require_given_a_bad_token_with_dots_keeps_the_plain_message(doorman, server):
    with pytest.raises(Unauthenticated) as caught:
        await doorman.require("a.b.c", "invoice:view", "7")
    assert caught.value.detail == "The token is not valid."
    assert server.to_doorman() == []


def unreachable(request):
    raise httpx.ConnectError("down")


def slow(request):
    raise httpx.ReadTimeout("slow")


@pytest.mark.parametrize(
    "answer, allowed",
    [
        pytest.param(httpx.Response(200, json={"allowed": True}), True, id="a yes"),
        pytest.param(httpx.Response(200, json={"allowed": False}), False, id="a no"),
        pytest.param(httpx.Response(200, json={"allowed": "false"}), False, id="a string is not a yes"),
        pytest.param(httpx.Response(200, json=[]), False, id="an unexpected body"),
        pytest.param(httpx.Response(200, text="<html>"), False, id="not JSON"),
        pytest.param(httpx.Response(503), False, id="doorman unavailable"),
        pytest.param(unreachable, False, id="doorman unreachable"),
        pytest.param(slow, False, id="doorman too slow"),
        pytest.param(httpx.Response(500, json={"allowed": True}), False, id="a yes in an error"),
    ],
)
async def test_only_a_clear_yes_allows(doorman, server, answer, allowed):
    server.on("POST", "/check", answer)
    assert await doorman.items.can(USER, "invoice:edit", "1") is allowed


async def test_log_lines_carry_the_app_and_the_verified_user_and_no_token(doorman):
    token = a_token()
    await doorman.verify(token)
    record = logging.LogRecord("billing", logging.INFO, __file__, 1, "paid %s", ("invoice 1",), None)
    line = JsonFormatter("billing").format(record)
    assert json.loads(line) | {"time": ""} == {
        "time": "",
        "level": "INFO",
        "logger": "billing",
        "app": "billing",
        "message": "paid invoice 1",
        "user_id": USER,
    }
    assert token not in line


async def test_a_refused_token_leaves_no_user_on_later_log_lines(doorman):
    await doorman.verify(a_token())
    with pytest.raises(Unauthenticated):
        await doorman.verify("junk")
    line = JsonFormatter("billing").format(logging.LogRecord("billing", logging.INFO, __file__, 1, "x", (), None))
    assert "user_id" not in json.loads(line)


class Clock:
    def __init__(self, monkeypatch):
        self.now = 1000.0
        monkeypatch.setattr("doorman_client.keys.time.monotonic", lambda: self.now)


def keyed(server, answers):
    server.on("GET", "/realms/doorman/protocol/openid-connect/certs", lambda request: answers[0])
    return Doorman(DEFINITION, client_secret=SECRET, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())


async def test_keys_follow_a_rotation_and_survive_an_outage(monkeypatch, server):
    clock, served = Clock(monkeypatch), [httpx.Response(200, json={"keys": [JWK]})]
    doorman = keyed(server, served)
    await doorman.verify(a_token())
    served[0] = httpx.Response(503)
    clock.now += 601
    await doorman.verify(a_token())
    for number in range(5):
        with pytest.raises(Unauthenticated):
            await doorman.verify(a_token(kid=f"forged-{number}"))
    assert len(server.to_keycloak("/certs")) == 2
    other = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(OTHER_KEY.public_key())) | {"kid": "k2", "use": "sig"}
    served[0] = httpx.Response(200, json={"keys": [other]})
    clock.now += 31
    assert (await doorman.verify(a_token(key=OTHER_KEY, kid="k2"))).user_id == USER
    with pytest.raises(Unauthenticated):
        await doorman.verify(a_token())


async def test_a_client_that_never_got_keys_asks_again_soon(monkeypatch, server):
    clock, served = Clock(monkeypatch), [httpx.Response(503)]
    doorman = keyed(server, served)
    for _ in range(2):
        with pytest.raises(Unauthenticated):
            await doorman.verify(a_token())
    served[0] = httpx.Response(200, json={"keys": [JWK]})
    clock.now += 6
    assert (await doorman.verify(a_token())).user_id == USER


async def test_a_withdrawn_key_stops_working_once_the_keys_are_old(monkeypatch, server):
    clock, served = Clock(monkeypatch), [httpx.Response(200, json={"keys": [JWK]})]
    doorman = keyed(server, served)
    await doorman.verify(a_token())
    served[0] = httpx.Response(200, json={"keys": []})
    clock.now += 599
    await doorman.verify(a_token())
    clock.now += 2
    with pytest.raises(Unauthenticated):
        await doorman.verify(a_token())
