"""Signing people in and out: `doorman.sessions`, against Keycloak answered in memory."""

import asyncio
import base64
import hashlib
import json
import logging
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
from conftest import DEFINITION, DOORMAN, REALM, SECRET, USER, a_token

from doorman_client import Definition, Doorman, DoormanError, MemoryStore, NoAccess, NotAllowed, Unauthenticated

INNER_REALM = "http://keycloak:8080/realms/doorman"
TOKEN = "/realms/doorman/protocol/openid-connect/token"
LOGOUT = "/realms/doorman/protocol/openid-connect/logout"
CALLBACK = "https://billing.example.com/callback"
ORIGIN = "https://billing.example.com"
NAME = "__Host-doorman-billing"


class Keycloak:
    """Keycloak's token endpoint: codes are good once, refresh tokens until refused."""

    def __init__(self, member: bool = True, expires_in: int = 300):
        self.codes: dict[str, dict] = {}
        self.refresh_tokens: set[str] = set()
        self.issued: list[str] = []
        self.member, self.expires_in = member, expires_in
        self.refusing_refresh = self.down = False

    def code_for(self, form: dict) -> str:
        code = f"code-{len(self.codes)}-abcdef"
        self.codes[code] = form
        return code

    def tokens(self) -> dict:
        number = len(self.issued)
        access = a_token(
            jti=f"access-{number}", resource_access={"billing": {"roles": ["member"] if self.member else []}}, exp=time.time() + 300
        )
        self.issued += [access, f"refresh-token-{number}-secret", f"id-token-{number}-secret"]
        self.refresh_tokens.add(f"refresh-token-{number}-secret")
        return {
            "access_token": access,
            "refresh_token": f"refresh-token-{number}-secret",
            "id_token": f"id-token-{number}-secret",
            "expires_in": self.expires_in,
            "refresh_expires_in": 1800,
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        form = dict(httpx.QueryParams(request.read().decode()))
        if form["grant_type"] == "client_credentials":
            return httpx.Response(200, json={"access_token": "app-token", "expires_in": 300})
        if (form.get("client_id"), form.get("client_secret")) != ("billing", SECRET):
            return httpx.Response(401, json={"error": "unauthorized_client"})
        if form["grant_type"] == "authorization_code":
            started = self.codes.pop(form.get("code"), None)
            if started is None or started["redirect_uri"] != form.get("redirect_uri"):
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": f"Code not valid {form.get('code')}"})
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            if challenge != started["code_challenge"]:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "PKCE verification failed"})
            return httpx.Response(200, json=self.tokens())
        if form["grant_type"] == "refresh_token":
            if self.refusing_refresh or form.get("refresh_token") not in self.refresh_tokens:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Session not active"})
            return httpx.Response(200, json=self.tokens())
        return httpx.Response(400, json={"error": "unsupported_grant_type"})


@pytest.fixture
def keycloak(server) -> Keycloak:
    keycloak = Keycloak()
    server.on("POST", TOKEN, keycloak)
    server.on("POST", LOGOUT, httpx.Response(204))
    return keycloak


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


def make(server, store, definition=DEFINITION, **settings) -> Doorman:
    options = dict(client_secret=SECRET, doorman_url=DOORMAN, realm_url=INNER_REALM, transport=server.transport(), store=store)
    return Doorman(definition, **(options | settings))


@pytest.fixture
def doorman(server, store, no_wait) -> Doorman:
    return make(server, store)


def sent_cookie(set_cookie: str) -> str:
    """What a browser sends back for a `Set-Cookie` value."""
    return set_cookie.split(";", 1)[0]


def attributes(set_cookie: str) -> list[str]:
    return [part.strip() for part in set_cookie.split(";")[1:]]


def query(url: str) -> dict[str, str]:
    return {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}


async def keycloak_answers(keycloak: Keycloak, url: str, **changes: str | None) -> str:
    """The callback URL Keycloak sends the browser to after the person signs in, with `changes` made to its query."""
    asked = query(url)
    answer = {"state": asked["state"], "session_state": "kc-session", "code": keycloak.code_for(asked)} | changes
    return f"{asked['redirect_uri']}?{urlencode({name: value for name, value in answer.items() if value is not None})}"


async def signed_in(doorman: Doorman, keycloak: Keycloak) -> str:
    """The Cookie header of a browser that went through sign-in."""
    start = await doorman.sessions.start()
    session = await doorman.sessions.finish(await keycloak_answers(keycloak, start.url), {"cookie": sent_cookie(start.cookie)})
    return sent_cookie(session)


async def test_start_sends_the_browser_to_the_issuers_sign_in_page_with_pkce(doorman, keycloak):
    start = await doorman.sessions.start()
    address, asked = urlsplit(start.url), query(start.url)
    assert f"{address.scheme}://{address.netloc}{address.path}" == f"{REALM}/protocol/openid-connect/auth"
    assert {name: asked[name] for name in ("client_id", "redirect_uri", "response_type", "code_challenge_method")} == {
        "client_id": "billing",
        "redirect_uri": CALLBACK,
        "response_type": "code",
        "code_challenge_method": "S256",
    }
    assert "openid" in asked["scope"].split()
    assert (len(asked["state"]) >= 22, len(asked["code_challenge"])) == (True, 43)


async def test_each_start_has_its_own_state(doorman, keycloak):
    first, second = await doorman.sessions.start(), await doorman.sessions.start()
    assert query(first.url)["state"] != query(second.url)["state"]
    assert sent_cookie(first.cookie) != sent_cookie(second.cookie)


@pytest.mark.parametrize(
    "callback, name, secure",
    [
        pytest.param(CALLBACK, NAME, ["Secure"], id="https: Secure and the __Host- prefix"),
        pytest.param("http://localhost:9100/callback", "doorman-billing", [], id="http on localhost: neither"),
    ],
)
async def test_cookies_are_http_only_lax_and_for_the_whole_site(server, store, keycloak, no_wait, callback, name, secure):
    doorman = make(server, store, Definition("billing", [callback], DEFINITION.resources, DEFINITION.roles))
    start = await doorman.sessions.start()
    assert sent_cookie(start.cookie).split("=")[0] == name
    assert attributes(start.cookie) == ["Max-Age=600", "Path=/", "HttpOnly", "SameSite=Lax", *secure]
    session = await doorman.sessions.finish(await keycloak_answers(keycloak, start.url), {"cookie": sent_cookie(start.cookie)})
    assert sent_cookie(session).split("=")[0] == name
    assert attributes(session) == ["Path=/", "HttpOnly", "SameSite=Lax", *secure]
    end = await doorman.sessions.end({"cookie": sent_cookie(session)})
    assert end.cookie == f"{name}=; " + "; ".join(["Max-Age=0", "Path=/", "HttpOnly", "SameSite=Lax", *secure])


async def test_the_first_redirect_address_as_written_is_used_and_start_may_name_another(server, store, keycloak, no_wait):
    written = Definition("billing", ["https://billing.example.com/z-callback", "https://billing.example.com/a-callback"])
    doorman = make(server, store, written)
    assert query((await doorman.sessions.start()).url)["redirect_uri"] == "https://billing.example.com/z-callback"
    start = await doorman.sessions.start("https://billing.example.com/a-callback")
    assert query(start.url)["redirect_uri"] == "https://billing.example.com/a-callback"
    url = await keycloak_answers(keycloak, start.url)
    session = await doorman.sessions.finish(url, {"cookie": sent_cookie(start.cookie)})
    assert (await doorman.sessions.user("GET", {"cookie": sent_cookie(session)})).user_id == USER


async def test_finish_exchanges_the_code_with_the_verifier_and_the_apps_secret(doorman, keycloak, server):
    cookie = await signed_in(doorman, keycloak)
    [exchange] = [r for r in server.to_keycloak("/token") if r.form["grant_type"] == "authorization_code"]
    assert set(exchange.form) == {"grant_type", "code", "redirect_uri", "code_verifier", "client_id", "client_secret"}
    assert exchange.form["redirect_uri"] == CALLBACK
    user = await doorman.sessions.user("GET", {"cookie": cookie})
    assert (user.user_id, user.roles) == (USER, {"member"})


async def test_finish_reads_only_the_query_so_a_proxy_may_change_scheme_and_host(doorman, keycloak):
    start = await doorman.sessions.start()
    url = (await keycloak_answers(keycloak, start.url)).replace("https://billing.example.com", "http://10.0.0.7:9100")
    session = await doorman.sessions.finish(url, {"cookie": sent_cookie(start.cookie)})
    assert (await doorman.sessions.user("GET", {"cookie": sent_cookie(session)})).user_id == USER


async def test_each_sign_in_is_a_new_session(doorman, keycloak):
    assert await signed_in(doorman, keycloak) != await signed_in(doorman, keycloak)


@pytest.mark.parametrize(
    "changes, cookie, said",
    [
        pytest.param({}, None, "start again", id="no sign-in cookie"),
        pytest.param({"state": "forged-state-forged-state"}, "own", "state", id="a wrong state"),
        pytest.param({"state": None}, "own", "state", id="no state"),
        pytest.param({"code": None}, "own", "code", id="no code"),
        pytest.param({"error": "access_denied", "code": None}, "own", "access_denied", id="Keycloak's error"),
        pytest.param({"error": "<script>alert(1)</script>", "code": None}, "own", "did not sign", id="an error that is not a plain word"),
        pytest.param({"code": "code-made-up"}, "own", "code", id="a code Keycloak refuses"),
        pytest.param({}, "other", "state", id="another browser's sign-in cookie"),
        pytest.param({}, "garbage", "start again", id="a cookie that is not a sign-in"),
    ],
)
async def test_a_sign_in_that_is_not_right_is_refused_and_makes_no_session(doorman, keycloak, store, changes, cookie, said):
    start, other = await doorman.sessions.start(), await doorman.sessions.start()
    url = await keycloak_answers(keycloak, start.url, **changes)
    sent = {"own": sent_cookie(start.cookie), "other": sent_cookie(other.cookie), "garbage": f"{NAME}=s.nonsense", None: ""}[cookie]
    with pytest.raises(Unauthenticated, match=said) as refused:
        await doorman.sessions.finish(url, {"cookie": sent})
    assert refused.value.status == 401
    assert store.size == 0
    assert "<script>" not in str(refused.value)


async def test_a_repeated_query_parameter_is_refused(doorman, keycloak):
    start = await doorman.sessions.start()
    url = await keycloak_answers(keycloak, start.url)
    with pytest.raises(Unauthenticated):
        await doorman.sessions.finish(f"{url}&state=forged-state-forged-state", {"cookie": sent_cookie(start.cookie)})


async def test_a_callback_replayed_is_refused_without_asking_keycloak_again(doorman, keycloak, server):
    start = await doorman.sessions.start()
    url = await keycloak_answers(keycloak, start.url)
    session = await doorman.sessions.finish(url, {"cookie": sent_cookie(start.cookie)})
    asked = len(server.to_keycloak("/token"))
    with pytest.raises(Unauthenticated):
        await doorman.sessions.finish(url, {"cookie": sent_cookie(session)})
    assert len(server.to_keycloak("/token")) == asked
    with pytest.raises(Unauthenticated, match="code"):
        await doorman.sessions.finish(url, {"cookie": sent_cookie(start.cookie)})


async def test_someone_who_is_not_a_member_gets_no_session(doorman, keycloak, store):
    keycloak.member = False
    with pytest.raises(NoAccess):
        await signed_in(doorman, keycloak)
    assert store.size == 0


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "post"])
@pytest.mark.parametrize(
    "origin",
    [
        pytest.param(None, id="no Origin"),
        pytest.param("https://evil.example.com", id="another site"),
        pytest.param("http://billing.example.com", id="the same host over http"),
        pytest.param("https://billing.example.com:8443", id="another port"),
        pytest.param("null", id="an opaque origin"),
    ],
)
async def test_a_change_from_another_origin_is_refused_before_the_session_is_read(doorman, keycloak, method, origin):
    cookie = await signed_in(doorman, keycloak)
    headers = {"cookie": cookie} | ({"origin": origin} if origin else {})
    with pytest.raises(NotAllowed) as refused:
        await doorman.sessions.user(method, headers)
    assert refused.value.status == 403


async def test_a_forged_request_is_refused_even_without_a_session(doorman, store):
    with pytest.raises(NotAllowed):
        await doorman.sessions.user("POST", {"origin": "https://evil.example.com"})


async def test_two_origin_headers_are_refused(doorman, keycloak):
    cookie = await signed_in(doorman, keycloak)
    with pytest.raises(NotAllowed):
        await doorman.sessions.user("POST", [("cookie", cookie), ("origin", ORIGIN), ("origin", "https://evil.example.com")])


@pytest.mark.parametrize("method", ["POST", "DELETE", "GET", "HEAD", "OPTIONS"])
async def test_the_apps_own_origin_and_safe_methods_pass(doorman, keycloak, method):
    cookie = await signed_in(doorman, keycloak)
    headers = {"cookie": cookie} | ({"origin": "HTTPS://Billing.Example.com:443"} if method in ("POST", "DELETE") else {})
    assert (await doorman.sessions.user(method, headers)).user_id == USER


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param(lambda cookie: {"COOKIE": cookie, "Origin": ORIGIN}, id="upper and mixed case names"),
        pytest.param(lambda cookie: [("Cookie", "theme=dark"), ("cookie", cookie), ("ORIGIN", ORIGIN)], id="pairs, two Cookie headers"),
        pytest.param(lambda cookie: [(b"cookie", cookie.encode()), (b"origin", ORIGIN.encode())], id="raw ASGI bytes"),
        pytest.param(lambda cookie: {"cookie": f"a=1;  {cookie} ;b=2; =; ;x", "origin": ORIGIN}, id="other cookies and stray separators"),
    ],
)
async def test_headers_are_read_whatever_their_case_and_shape(doorman, keycloak, headers):
    cookie = await signed_in(doorman, keycloak)
    assert (await doorman.sessions.user("POST", headers(cookie))).user_id == USER


@pytest.mark.parametrize(
    "cookie",
    [
        pytest.param("", id="empty"),
        pytest.param(";;;", id="only separators"),
        pytest.param("=", id="no name"),
        pytest.param(NAME, id="a name without a value"),
        pytest.param(f"{NAME}=", id="an empty value"),
        pytest.param(f"{NAME}=s.short", id="a value of the wrong length"),
        pytest.param(f"{NAME}=s.{'A' * 43}", id="a session nobody started"),
        pytest.param(f'{NAME}="s.{"A" * 43}', id="a stray quote"),
        pytest.param(f"{NAME}=s.{'é' * 43}", id="letters outside the alphabet"),
        pytest.param(f"{NAME}={'x' * 10_000}", id="far too long"),
        pytest.param("doorman-billing=s." + "A" * 43, id="without the __Host- prefix"),
        pytest.param("\x00\xff garbage", id="garbage"),
    ],
)
async def test_a_malformed_or_unknown_cookie_is_simply_not_signed_in(doorman, cookie):
    with pytest.raises(Unauthenticated) as refused:
        await doorman.sessions.user("GET", {"cookie": cookie})
    assert refused.value.status == 401


async def test_two_different_session_cookies_are_not_signed_in(doorman, keycloak):
    first, second = await signed_in(doorman, keycloak), await signed_in(doorman, keycloak)
    with pytest.raises(Unauthenticated):
        await doorman.sessions.user("GET", {"cookie": f"{first}; {second}"})


@pytest.fixture
def later(monkeypatch):
    """Moves the sessions' clocks on, wall and monotonic, by the seconds added to the list."""
    shift = [0.0]
    wall, steady = time.time, time.monotonic
    monkeypatch.setattr("doorman_client.sessions.time.time", lambda: wall() + shift[0])
    monkeypatch.setattr("doorman_client.stores.time.monotonic", lambda: steady() + shift[0])
    return shift


async def test_a_token_about_to_expire_is_renewed_and_kept(doorman, keycloak, server, later):
    cookie = await signed_in(doorman, keycloak)
    later[0] = 280
    assert (await doorman.sessions.user("GET", {"cookie": cookie})).user_id == USER
    refreshes = [r.form for r in server.to_keycloak("/token") if r.form["grant_type"] == "refresh_token"]
    assert [(r["refresh_token"], r["client_id"], r["client_secret"]) for r in refreshes] == [("refresh-token-0-secret", "billing", SECRET)]
    await doorman.sessions.user("GET", {"cookie": cookie})
    assert len([r for r in server.to_keycloak("/token") if r.form["grant_type"] == "refresh_token"]) == 1


async def test_a_token_with_time_left_is_not_renewed(doorman, keycloak, server, later):
    cookie = await signed_in(doorman, keycloak)
    later[0] = 200
    await doorman.sessions.user("GET", {"cookie": cookie})
    assert [r for r in server.to_keycloak("/token") if r.form["grant_type"] == "refresh_token"] == []


def slow_for(keycloak: Keycloak, refresh_token: str, reached: asyncio.Event, release: asyncio.Event):
    """Keycloak's token endpoint, which sets `reached` on a renewal of this one refresh token and keeps it waiting until
    `release` is set."""

    async def answer(request: httpx.Request) -> httpx.Response:
        if dict(httpx.QueryParams(request.read().decode())).get("refresh_token") == refresh_token:
            reached.set()
            await release.wait()
        return keycloak(request)

    return answer


async def test_a_slow_renewal_of_one_session_does_not_hold_up_another(doorman, keycloak, server, later):
    first, second = await signed_in(doorman, keycloak), await signed_in(doorman, keycloak)
    reached, release = asyncio.Event(), asyncio.Event()
    server.on("POST", TOKEN, slow_for(keycloak, "refresh-token-0-secret", reached, release))
    later[0] = 400
    stuck = asyncio.create_task(doorman.sessions.user("GET", {"cookie": first}))
    await reached.wait()
    assert (await asyncio.wait_for(doorman.sessions.user("GET", {"cookie": second}), 2)).user_id == USER
    release.set()
    assert (await stuck).user_id == USER


async def test_requests_at_once_on_one_session_renew_it_once_and_leave_no_lock_behind(doorman, keycloak, server, later):
    cookie = await signed_in(doorman, keycloak)
    reached, release = asyncio.Event(), asyncio.Event()
    server.on("POST", TOKEN, slow_for(keycloak, "refresh-token-0-secret", reached, release))
    later[0] = 400
    waiting = [asyncio.create_task(doorman.sessions.user("GET", {"cookie": cookie})) for _ in range(3)]
    await reached.wait()
    await asyncio.sleep(0.01)
    release.set()
    assert {user.user_id for user in await asyncio.gather(*waiting)} == {USER}
    assert len([r for r in server.to_keycloak("/token") if r.form["grant_type"] == "refresh_token"]) == 1
    assert doorman.sessions._renewals[asyncio.get_running_loop()] == {}


async def test_a_failed_renewal_leaves_no_lock_behind(doorman, keycloak, later):
    cookie = await signed_in(doorman, keycloak)
    keycloak.down, later[0] = True, 400
    with pytest.raises(DoormanError):
        await doorman.sessions.user("GET", {"cookie": cookie})
    assert doorman.sessions._renewals[asyncio.get_running_loop()] == {}


async def test_a_renewal_keycloak_refuses_ends_the_session(doorman, keycloak, server, store, later):
    cookie = await signed_in(doorman, keycloak)
    keycloak.refusing_refresh, later[0] = True, 400
    with pytest.raises(Unauthenticated, match="sign in again"):
        await doorman.sessions.user("GET", {"cookie": cookie})
    assert store.size == 0
    keycloak.refusing_refresh = False
    with pytest.raises(Unauthenticated):
        await doorman.sessions.user("GET", {"cookie": cookie})


async def test_keycloak_out_of_reach_keeps_the_session_for_later(doorman, keycloak, store, later):
    cookie = await signed_in(doorman, keycloak)
    keycloak.down, later[0] = True, 400
    with pytest.raises(DoormanError) as failed:
        await doorman.sessions.user("GET", {"cookie": cookie})
    assert (type(failed.value), failed.value.status, store.size) == (DoormanError, None, 1)
    keycloak.down = False
    assert (await doorman.sessions.user("GET", {"cookie": cookie})).user_id == USER


async def test_a_renewal_that_says_the_person_left_is_no_access(doorman, keycloak, later):
    cookie = await signed_in(doorman, keycloak)
    keycloak.member, later[0] = False, 400
    with pytest.raises(NoAccess):
        await doorman.sessions.user("GET", {"cookie": cookie})


async def test_a_session_idle_past_keycloaks_limit_is_gone(doorman, keycloak, later):
    cookie = await signed_in(doorman, keycloak)
    later[0] = 1801
    with pytest.raises(Unauthenticated):
        await doorman.sessions.user("GET", {"cookie": cookie})


async def test_end_forgets_the_session_ends_keycloaks_and_gives_its_sign_out_address(server, store, keycloak, no_wait):
    home = Definition("billing", [CALLBACK], DEFINITION.resources, DEFINITION.roles, "https://billing.example.com/")
    doorman = make(server, store, home)
    cookie = await signed_in(doorman, keycloak)
    end = await doorman.sessions.end({"cookie": cookie})
    address, asked = urlsplit(end.url), query(end.url)
    assert f"{address.scheme}://{address.netloc}{address.path}" == f"{REALM}/protocol/openid-connect/logout"
    assert (asked["client_id"], asked["post_logout_redirect_uri"]) == ("billing", "https://billing.example.com/")
    [logout] = server.to_keycloak("/logout")
    assert logout.form == {"client_id": "billing", "client_secret": SECRET, "refresh_token": "refresh-token-0-secret"}
    assert store.size == 0
    with pytest.raises(Unauthenticated):
        await doorman.sessions.user("GET", {"cookie": cookie})


async def test_end_without_a_session_still_clears_the_cookie(doorman, server):
    end = await doorman.sessions.end({})
    assert (end.cookie.startswith(f"{NAME}=;"), "post_logout_redirect_uri" in end.url, server.to_keycloak("/logout")) == (True, False, [])


async def test_end_works_when_keycloak_cannot_be_reached(doorman, keycloak, server, store, caplog):
    cookie = await signed_in(doorman, keycloak)

    def fail(request):
        raise httpx.ConnectError("down")

    server.on("POST", LOGOUT, fail)
    end = await doorman.sessions.end({"cookie": cookie})
    assert (end.url.startswith(REALM), store.size) == (True, 0)
    assert "sign-out" in caplog.text


WELL_KNOWN = "/realms/doorman/.well-known/openid-configuration"
HOME = Definition("billing", [CALLBACK], DEFINITION.resources, DEFINITION.roles, "https://billing.example.com/home")


def unreachable(request):
    raise httpx.ConnectError("down")


@pytest.mark.parametrize(
    "definition, address",
    [
        pytest.param(HOME, "https://billing.example.com/home", id="to the home address"),
        pytest.param(DEFINITION, f"{ORIGIN}/", id="to the app's own origin without one"),
    ],
)
async def test_end_works_when_the_issuer_is_not_yet_known_and_keycloak_cannot_be_reached(
    server, store, keycloak, no_wait, caplog, definition, address
):
    cookie = await signed_in(make(server, store, definition), keycloak)
    restarted = make(server, store, definition)
    server.on("GET", WELL_KNOWN, unreachable)
    server.on("POST", LOGOUT, unreachable)
    end = await restarted.sessions.end({"cookie": cookie})
    assert (end.url, end.cookie.startswith(f"{NAME}=;"), store.size) == (address, True, 0)
    assert "sign-out" in caplog.text


async def test_the_store_given_is_used_and_holds_no_session_id_as_its_key(server, keycloak, no_wait):
    kept: dict[str, tuple[str, int]] = {}

    class Shared:
        async def get(self, key):
            return kept.get(key, (None, 0))[0]

        async def set(self, key, value, seconds):
            kept[key] = (value, seconds)

        async def delete(self, key):
            kept.pop(key, None)

        async def replace(self, key, value, seconds):
            if key not in kept:
                return False
            kept[key] = (value, seconds)
            return True

    doorman = make(server, Shared())
    cookie = await signed_in(doorman, keycloak)
    session_id = cookie.split("=", 1)[1]
    [(key, (value, seconds))] = kept.items()
    assert (session_id.removeprefix("s.") in key, "refresh-token-0-secret" in value, seconds) == (False, True, 1800)
    assert (await doorman.sessions.user("GET", {"cookie": cookie})).user_id == USER


async def test_the_memory_store_forgets_after_its_time(later):
    store = MemoryStore()
    await store.set("a", "1", 10)
    await store.set("b", "2", 100)
    later[0] = 11
    assert (await store.get("a"), await store.get("b"), store.size) == (None, "2", 1)
    await store.delete("b")
    await store.delete("b")
    assert store.size == 0


async def test_signing_in_needs_a_redirect_address(server, store, no_wait):
    doorman = Doorman(client_id="billing", client_secret=SECRET, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())
    with pytest.raises(ValueError, match="redirect"):
        await doorman.sessions.start()


async def test_no_secret_token_code_or_cookie_shows_in_errors_logs_or_reprs(doorman, keycloak, server, store, later, caplog):
    caplog.set_level(logging.DEBUG)
    shown: list[str] = []

    def show(*values: object) -> None:
        shown.extend(text for value in values for text in (str(value), repr(value)))

    start = await doorman.sessions.start()
    show(start, doorman, doorman.sessions, store)
    url = await keycloak_answers(keycloak, start.url)
    code = query(url)["code"]
    for wrong in (url.replace("state=", "state=x"), f"{url}&error=access_denied"):
        try:
            await doorman.sessions.finish(wrong, {"cookie": sent_cookie(start.cookie)})
        except DoormanError as error:
            show(error, error.detail, error.__cause__, error.__context__)
    session = await doorman.sessions.finish(url, {"cookie": sent_cookie(start.cookie)})
    try:
        await doorman.sessions.finish(url, {"cookie": sent_cookie(start.cookie)})
    except DoormanError as error:
        show(error, error.detail, error.__cause__, error.__context__)
    user = await doorman.sessions.user("GET", {"cookie": sent_cookie(session)})
    later[0] = 400
    keycloak.refusing_refresh = True
    try:
        await doorman.sessions.user("GET", {"cookie": sent_cookie(session)})
    except DoormanError as error:
        show(error, error.detail, error.__cause__, error.__context__)
    keycloak.refusing_refresh, later[0] = False, 0
    session = await signed_in(doorman, keycloak)
    end = await doorman.sessions.end({"cookie": session})
    show(user, session.split("=")[0], end.__repr__(), doorman.sessions, store)
    secrets = [
        SECRET,
        code,
        query(start.url)["state"],
        sent_cookie(start.cookie).split("=", 1)[1],
        sent_cookie(session).split("=", 1)[1],
        *keycloak.issued,
    ]
    everything = "\n".join(shown) + caplog.text
    assert [secret for secret in secrets if secret in everything] == []
    assert len(server.sent) > 5


LOCAL = "http://localhost:9100/callback"
BOTH = Definition("billing", [LOCAL, CALLBACK], DEFINITION.resources, DEFINITION.roles)


@pytest.mark.parametrize(
    "chosen, settings, name, secure, origin",
    [
        pytest.param(None, {}, "doorman-billing", [], "http://localhost:9100", id="the definition's first by default"),
        pytest.param(CALLBACK, {"redirect_uri": CALLBACK}, NAME, ["Secure"], ORIGIN, id="given to Doorman"),
        pytest.param(CALLBACK, {}, NAME, ["Secure"], ORIGIN, id="from DOORMAN_REDIRECT_URI"),
    ],
)
async def test_one_redirect_address_sets_the_cookie_and_the_origin(
    server, store, keycloak, no_wait, monkeypatch, chosen, settings, name, secure, origin
):
    if chosen and not settings:
        monkeypatch.setenv("DOORMAN_REDIRECT_URI", chosen)
    doorman = make(server, store, BOTH, **settings)
    start = await doorman.sessions.start()
    assert (query(start.url)["redirect_uri"], sent_cookie(start.cookie).split("=")[0]) == (chosen or LOCAL, name)
    session = await doorman.sessions.finish(await keycloak_answers(keycloak, start.url), {"cookie": sent_cookie(start.cookie)})
    assert attributes(session) == ["Path=/", "HttpOnly", "SameSite=Lax", *secure]
    assert (await doorman.sessions.user("POST", {"cookie": sent_cookie(session), "origin": origin})).user_id == USER
    other = ORIGIN if origin != ORIGIN else "http://localhost:9100"
    with pytest.raises(NotAllowed):
        await doorman.sessions.user("POST", {"cookie": sent_cookie(session), "origin": other})


def test_a_redirect_address_the_definition_does_not_list_is_refused(server, store, no_wait):
    with pytest.raises(ValueError, match="redirect_uris"):
        make(server, store, BOTH, redirect_uri="https://elsewhere.example.com/callback")


@pytest.mark.parametrize(
    "asked",
    [
        pytest.param("https://elsewhere.example.com/callback", id="not listed"),
        pytest.param(LOCAL, id="listed, but of another origin"),
    ],
)
async def test_start_refuses_an_address_that_is_not_this_deployments(server, store, no_wait, asked):
    doorman = make(server, store, BOTH, redirect_uri=CALLBACK)
    with pytest.raises(ValueError, match="redirect"):
        await doorman.sessions.start(asked)


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"error": "invalid_client"}, id="invalid_client"),
        pytest.param({"error": "unauthorized_client"}, id="unauthorized_client"),
    ],
)
@pytest.mark.parametrize("status", [400, 401])
async def test_the_apps_credentials_refused_keep_the_session(doorman, keycloak, server, store, later, answer, status):
    cookie = await signed_in(doorman, keycloak)
    server.on("POST", TOKEN, httpx.Response(status, json=answer))
    later[0] = 400
    with pytest.raises(DoormanError, match="credentials") as failed:
        await doorman.sessions.user("GET", {"cookie": cookie})
    assert (type(failed.value), store.size) == (DoormanError, 1)
    start = await doorman.sessions.start()
    url = await keycloak_answers(keycloak, start.url)
    with pytest.raises(DoormanError, match="credentials") as failed:
        await doorman.sessions.finish(url, {"cookie": sent_cookie(start.cookie)})
    assert type(failed.value) is DoormanError


async def test_end_waits_for_a_renewal_under_way_and_nothing_is_written_back(doorman, keycloak, server, store, later):
    cookie = await signed_in(doorman, keycloak)
    reached, release = asyncio.Event(), asyncio.Event()
    server.on("POST", TOKEN, slow_for(keycloak, "refresh-token-0-secret", reached, release))
    later[0] = 400
    renewing = asyncio.create_task(doorman.sessions.user("GET", {"cookie": cookie}))
    await reached.wait()
    ending = asyncio.create_task(doorman.sessions.end({"cookie": cookie}))
    await asyncio.sleep(0.01)
    release.set()
    await asyncio.gather(renewing, ending, return_exceptions=True)
    assert store.size == 0
    assert [r.form["refresh_token"] for r in server.to_keycloak("/logout")] == ["refresh-token-3-secret"]


async def test_a_renewal_does_not_bring_back_a_session_ended_meanwhile(doorman, keycloak, server, store, later):
    cookie = await signed_in(doorman, keycloak)
    reached, release = asyncio.Event(), asyncio.Event()
    server.on("POST", TOKEN, slow_for(keycloak, "refresh-token-0-secret", reached, release))
    later[0] = 400
    renewing = asyncio.create_task(doorman.sessions.user("GET", {"cookie": cookie}))
    await reached.wait()
    [key] = list(store._kept)
    await store.delete(key)
    release.set()
    with pytest.raises(Unauthenticated):
        await renewing
    assert store.size == 0


async def test_a_refused_renewal_uses_the_tokens_another_process_just_stored(doorman, keycloak, server, store, later):
    cookie = await signed_in(doorman, keycloak)
    reached, release = asyncio.Event(), asyncio.Event()
    server.on("POST", TOKEN, slow_for(keycloak, "refresh-token-0-secret", reached, release))
    later[0] = 400
    renewing = asyncio.create_task(doorman.sessions.user("GET", {"cookie": cookie}))
    await reached.wait()
    [key] = list(store._kept)
    renewed = keycloak.tokens()
    kept = {"access_token": renewed["access_token"], "refresh_token": renewed["refresh_token"], "expires_at": time.time() + 400 + 300}
    await store.set(key, json.dumps(kept), 1800)
    keycloak.refusing_refresh = True
    release.set()
    assert (await renewing).user_id == USER
    assert json.loads(await store.get(key))["refresh_token"] == renewed["refresh_token"]


@pytest.mark.parametrize("padding, signed", [pytest.param(0, True, id="at the cap"), pytest.param(1, False, id="one past it")])
async def test_a_cookie_header_past_its_cap_is_not_read(doorman, keycloak, padding, signed):
    from doorman_client.sessions import MOST_COOKIE_TEXT

    cookie = await signed_in(doorman, keycloak)
    filler = "x=" + "y" * (MOST_COOKIE_TEXT - len(cookie) - len("; x=") + padding)
    header = f"{cookie}; {filler}"
    assert len(header) == MOST_COOKIE_TEXT + padding
    if signed:
        assert (await doorman.sessions.user("GET", {"cookie": header})).user_id == USER
    else:
        with pytest.raises(Unauthenticated):
            await doorman.sessions.user("GET", {"cookie": header})


async def test_a_store_that_reads_as_false_is_still_the_one_used(server, keycloak, no_wait):
    class Empty(MemoryStore):
        def __len__(self):
            return 0

    given = Empty()
    doorman = make(server, given)
    await signed_in(doorman, keycloak)
    assert given.size == 1


async def test_the_memory_store_keeps_at_most_its_size_dropping_the_oldest(later):
    store = MemoryStore(most=3)
    for name in "abcd":
        await store.set(name, name, 100)
    assert [await store.get(name) for name in "abcd"] == [None, "b", "c", "d"]
    await store.set("b", "B", 100)
    await store.set("e", "e", 100)
    assert [await store.get(name) for name in "bcde"] == ["B", None, "d", "e"]


async def test_the_memory_store_drops_what_expired_before_anything_still_good(later):
    store = MemoryStore(most=2)
    await store.set("a", "1", 100)
    await store.set("b", "2", 10)
    later[0] = 11
    await store.set("c", "3", 100)
    assert (await store.get("a"), await store.get("c"), store.size) == ("1", "3", 2)


class Shared(MemoryStore):
    """One store shared by two processes of the app. `meanwhile`, when set, runs once, just before the next write: what
    another process does between a renewal's last read and its write."""

    meanwhile = None

    async def _first(self):
        step, self.meanwhile = self.meanwhile, None
        if step is not None:
            await step()

    async def set(self, key, value, seconds):
        await self._first()
        await super().set(key, value, seconds)

    async def replace(self, key, value, seconds):
        await self._first()
        return await super().replace(key, value, seconds)


async def test_a_session_another_process_ends_during_a_renewal_is_not_written_back(server, keycloak, no_wait, later):
    store = Shared()
    renewing, ending = make(server, store), make(server, store)
    cookie = await signed_in(renewing, keycloak)
    store.meanwhile = lambda: ending.sessions.end({"cookie": cookie})
    later[0] = 400
    with pytest.raises(Unauthenticated):
        await renewing.sessions.user("GET", {"cookie": cookie})
    assert (store.meanwhile, store.size) == (None, 0)
    with pytest.raises(Unauthenticated):
        await renewing.sessions.user("GET", {"cookie": cookie})


async def test_the_memory_store_replaces_only_a_value_it_still_holds(later):
    store = MemoryStore(most=2)
    await store.set("a", "1", 10)
    await store.set("b", "2", 100)
    assert (await store.replace("a", "one", 200), await store.replace("c", "3", 100)) == (True, False)
    later[0] = 50
    assert (await store.get("a"), await store.get("c"), store.size) == ("one", None, 2)
    later[0] = 101
    assert (await store.replace("b", "two", 100), await store.get("b"), store.size) == (False, None, 1)


def test_a_store_without_replace_is_refused_when_the_client_is_made(server, no_wait):
    class Old:
        async def get(self, key):
            return None

        async def set(self, key, value, seconds):
            pass

        async def delete(self, key):
            pass

    with pytest.raises(TypeError, match="replace"):
        make(server, Old())
