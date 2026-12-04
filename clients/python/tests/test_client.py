import json
import logging
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from doorman_client import Doorman, JsonFormatter, NoAccess, Unauthenticated
from doorman_client.fastapi import signed_in

REALM = "https://id.example.com/realms/doorman"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k1", "use": "sig"}


def a_token(key=KEY, kid="k1", **changes):
    claims = {
        "sub": "ana",
        "iss": REALM,
        "aud": ["billing", "doorman-api"],
        "azp": "billing",
        "typ": "Bearer",
        "exp": time.time() + 60,
        "resource_access": {"billing": {"roles": ["member"]}},
    } | changes
    return jwt.encode({name: value for name, value in claims.items() if value is not None}, key, algorithm="RS256", headers={"kid": kid})


def a_doorman(check=lambda request: httpx.Response(200, json={"allowed": True}), seen=None):
    def handle(request):
        if seen is not None:
            seen.append(request.url.path)
        if request.url.path.endswith("/certs"):
            return httpx.Response(200, json={"keys": [JWK]})
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "service", "expires_in": 300})
        return check(request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return Doorman(REALM, "https://doorman.example.com", "billing", "secret", http=http)


async def test_a_valid_token_gives_the_user_and_this_apps_roles():
    principal = await a_doorman().verify(a_token())
    assert (principal.user_id, principal.roles) == ("ana", {"member"})


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(a_token(exp=time.time() - 1), id="expired"),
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
async def test_a_token_that_is_not_ours_is_refused(token):
    with pytest.raises(Unauthenticated):
        await a_doorman().verify(token)


@pytest.mark.parametrize(
    "access",
    [
        pytest.param({}, id="no roles anywhere"),
        pytest.param({"reports": {"roles": ["member"]}}, id="a member of another app only"),
        pytest.param({"billing": {"roles": []}}, id="an empty role list"),
        pytest.param({"billing": {"roles": ["viewer"]}}, id="a leftover role without membership"),
    ],
)
async def test_a_person_without_a_role_here_is_refused(access):
    with pytest.raises(NoAccess):
        await a_doorman().verify(a_token(resource_access=access))


async def test_forged_key_ids_do_not_refetch_the_keys_every_time():
    seen = []
    doorman = a_doorman(seen=seen)
    for number in range(5):
        with pytest.raises(Unauthenticated):
            await doorman.verify(a_token(kid=f"forged-{number}"))
    assert len([path for path in seen if path.endswith("/certs")]) == 1


def unreachable(request):
    raise httpx.ConnectError("down")


def slow(request):
    raise httpx.ReadTimeout("slow")


@pytest.mark.parametrize(
    "check, allowed",
    [
        pytest.param(lambda r: httpx.Response(200, json={"allowed": True}), True, id="a yes"),
        pytest.param(lambda r: httpx.Response(200, json={"allowed": False}), False, id="a no"),
        pytest.param(lambda r: httpx.Response(200, json={"allowed": "false"}), False, id="a string is not a yes"),
        pytest.param(lambda r: httpx.Response(200, json=[]), False, id="an unexpected body"),
        pytest.param(lambda r: httpx.Response(200, text="<html>"), False, id="not JSON"),
        pytest.param(lambda r: httpx.Response(503), False, id="doorman unavailable"),
        pytest.param(unreachable, False, id="doorman unreachable"),
        pytest.param(slow, False, id="doorman too slow"),
        pytest.param(lambda r: httpx.Response(500, json={"allowed": True}), False, id="a yes in an error"),
    ],
)
async def test_only_a_clear_yes_allows(check, allowed):
    assert await a_doorman(check).can("ana", "invoice:edit", "invoice", "1") is allowed


async def test_a_refused_service_token_is_renewed_once():
    answers = iter([httpx.Response(401), httpx.Response(200, json={"allowed": True})])
    seen = []
    doorman = a_doorman(lambda request: next(answers), seen)
    assert await doorman.can("ana", "invoice:edit", "invoice", "1") is True
    assert len([path for path in seen if path.endswith("/token")]) == 2


@pytest.mark.parametrize(
    "headers, shown",
    [
        pytest.param({"Authorization": f"Bearer {a_token()}"}, "ana", id="a member gets in"),
        pytest.param({}, "bearer token is required", id="no token"),
        pytest.param({"Authorization": "Bearer junk"}, "not valid", id="a bad token"),
        pytest.param({"Authorization": f"Bearer {a_token(resource_access={})}"}, "no role", id="no role"),
    ],
)
def test_the_fastapi_dependency(headers, shown):
    app = FastAPI()
    doorman = a_doorman()

    @app.get("/me")
    async def me(user=Depends(signed_in(doorman))):
        return {"id": user.user_id}

    assert shown in TestClient(app).get("/me", headers=headers).text


async def test_log_lines_carry_the_app_and_the_verified_user_and_no_token():
    token = a_token()
    await a_doorman().verify(token)
    record = logging.LogRecord("billing", logging.INFO, __file__, 1, "paid %s", ("invoice 1",), None)
    line = JsonFormatter("billing").format(record)
    assert json.loads(line) | {"time": ""} == {
        "time": "",
        "level": "INFO",
        "logger": "billing",
        "app": "billing",
        "message": "paid invoice 1",
        "user_id": "ana",
    }
    assert token not in line


async def test_a_check_sends_what_was_asked():
    sent = []
    await a_doorman(lambda r: sent.append(json.loads(r.content)) or httpx.Response(200, json={"allowed": True})).can(
        "ana", "invoice:edit", "invoice", "7"
    )
    assert sent == [{"user_id": "ana", "permission": "invoice:edit", "resource_type": "invoice", "resource_id": "7"}]


async def test_a_nonsense_token_answer_is_a_no():
    doorman = a_doorman()
    doorman._http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"null")))
    assert await doorman.can("ana", "invoice:edit", "invoice", "1") is False


def test_requests_time_out_by_default():
    assert Doorman(REALM, "https://doorman.example.com", "billing", "secret")._http.timeout == httpx.Timeout(5)


class Clock:
    def __init__(self, monkeypatch):
        self.now = 1000.0
        monkeypatch.setattr("doorman_client.client.time.monotonic", lambda: self.now)


async def test_keys_follow_a_rotation_and_survive_an_outage(monkeypatch):
    clock, served, fetches = Clock(monkeypatch), [httpx.Response(200, json={"keys": [JWK]})], []

    def handle(request):
        fetches.append(request.url.path)
        return served[0]

    doorman = Doorman(REALM, "https://d", "billing", "s", http=httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    await doorman.verify(a_token())
    served[0] = httpx.Response(503)
    clock.now += 601
    await doorman.verify(a_token())
    for number in range(5):
        with pytest.raises(Unauthenticated):
            await doorman.verify(a_token(kid=f"forged-{number}"))
    assert len(fetches) == 2
    other = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(OTHER_KEY.public_key())) | {"kid": "k2", "use": "sig"}
    served[0] = httpx.Response(200, json={"keys": [other]})
    clock.now += 31
    assert (await doorman.verify(a_token(key=OTHER_KEY, kid="k2"))).user_id == "ana"
    with pytest.raises(Unauthenticated):
        await doorman.verify(a_token())


async def test_a_refused_token_leaves_no_user_on_later_log_lines():
    doorman = a_doorman()
    await doorman.verify(a_token())
    with pytest.raises(Unauthenticated):
        await doorman.verify("junk")
    line = JsonFormatter("billing").format(logging.LogRecord("billing", logging.INFO, __file__, 1, "x", (), None))
    assert "user_id" not in json.loads(line)


@pytest.mark.parametrize(
    "token, status",
    [pytest.param("junk", 401, id="a bad token"), pytest.param(a_token(resource_access={}), 403, id="no role")],
)
def test_the_fastapi_dependency_tells_unknown_from_unwelcome(token, status):
    app = FastAPI()

    @app.get("/me")
    async def me(user=Depends(signed_in(a_doorman()))):
        return {}

    assert TestClient(app).get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == status


async def test_a_client_that_never_got_keys_asks_again_soon(monkeypatch):
    clock, answers = Clock(monkeypatch), [httpx.Response(503), httpx.Response(200, json={"keys": [JWK]})]
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: answers.pop(0)))
    doorman = Doorman(REALM, "https://d", "billing", "s", http=http)
    for _ in range(2):
        with pytest.raises(Unauthenticated):
            await doorman.verify(a_token())
    clock.now += 6
    assert (await doorman.verify(a_token())).user_id == "ana"


async def test_a_withdrawn_key_stops_working_once_the_keys_are_old(monkeypatch):
    clock, served = Clock(monkeypatch), [[JWK]]
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": served[0]})))
    doorman = Doorman(REALM, "https://d", "billing", "s", http=http)
    await doorman.verify(a_token())
    served[0] = []
    clock.now += 599
    await doorman.verify(a_token())
    clock.now += 2
    with pytest.raises(Unauthenticated):
        await doorman.verify(a_token())
