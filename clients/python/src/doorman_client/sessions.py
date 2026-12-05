"""`doorman.sessions`: signing people in and out of the app through Keycloak, with no web framework.

Calls take and give plain values: a method, a URL, the request's headers, and `Set-Cookie` values to send back. The
browser holds only a random session ID in a cookie; the tokens stay in the `Store`, under a digest of that ID.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
import weakref
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode, urlsplit

from doorman_client.errors import DoormanError, NotAllowed, Unauthenticated
from doorman_client.keys import Keys
from doorman_client.principal import Principal
from doorman_client.stores import Store
from doorman_client.transport import RENEW_EARLY, Connection

SIGN_IN_SECONDS = 600
"""How long a started sign-in may take, from `start` to `finish`."""
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SESSION = re.compile(r"s\.[A-Za-z0-9_-]{43}")
SIGN_IN = re.compile(r"in\.([A-Za-z0-9_-]{43})\.([A-Za-z0-9_-]{64})\.([A-Za-z0-9_-]{1,2000})")
ERROR_CODE = re.compile(r"[a-z_]{1,64}")
MOST_COOKIE_TEXT = 16_384
APP_REFUSED = frozenset({"invalid_client", "unauthorized_client"})
logger = logging.getLogger("doorman_client")
Headers = Mapping[str, str] | Iterable[tuple[str | bytes, str | bytes]]
"""A request's headers: a mapping (any letter case), or name-value pairs, such as ASGI's raw byte pairs."""


@dataclass(frozen=True)
class Redirect:
    """Where to send the browser, and the `Set-Cookie` value to send with it. Neither is shown by `repr`: they hold
    a sign-in's state and the session's cookie."""

    url: str = field(repr=False)
    cookie: str = field(repr=False)


class Sessions:
    """People signed in to the app, with Keycloak's authorization code flow and PKCE.

    Example:
        ```python
        start = await doorman.sessions.start()                  # send the browser to start.url, with start.cookie
        cookie = await doorman.sessions.finish(url, headers)    # on the redirect address: the URL as received
        user = await doorman.sessions.user(method, headers)     # on every request: a Principal
        end = await doorman.sessions.end(headers)               # send the browser to end.url, with end.cookie
        ```

    Every refusal is a `DoormanError`: `Unauthenticated` (401) for no session or a sign-in gone wrong, `NoAccess` (403)
    for an account that is not a member, `NotAllowed` (403) for a change sent from another site. No error, log line or
    `repr` holds a token, a code, a state or a cookie's value.
    """

    def __init__(
        self,
        connection: Connection,
        keys: Keys,
        client_id: str,
        credentials: Callable[[], dict[str, str]],
        redirect_uris: Iterable[str],
        home_url: str | None,
        store: Store,
        redirect_uri: str | None = None,
    ):
        self._connection, self._keys, self._client_id = connection, keys, client_id
        self._credentials, self._home_url, self._store = credentials, home_url, store
        if not callable(getattr(store, "replace", None)):
            raise TypeError(f"The store {type(store).__name__} has no replace: a Store needs get, set, delete and replace.")
        self._listed = tuple(redirect_uris)
        if redirect_uri is not None and self._listed and redirect_uri not in self._listed:
            raise ValueError(f"The redirect address {redirect_uri!r} is not one of the definition's redirect_uris.")
        self._redirect = redirect_uri or next(iter(self._listed), None)
        self._origin = _origin(self._redirect) if self._redirect else None
        secure = self._redirect is not None and self._redirect.startswith("https://")
        self._name = f"__Host-doorman-{client_id}" if secure else f"doorman-{client_id}"
        self._attributes = "Path=/; HttpOnly; SameSite=Lax" + ("; Secure" if secure else "")
        self._renewals: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, _Turn]] = weakref.WeakKeyDictionary()

    def __repr__(self) -> str:
        return f"Sessions(client_id={self._client_id!r}, store={type(self._store).__name__})"

    @property
    def cookie_name(self) -> str:
        """The cookie's name: the app's, with the `__Host-` prefix when the app is served over https."""
        return self._name

    async def start(self, redirect_uri: str | None = None) -> Redirect:
        """Starts a sign-in: send the browser to `url` with `cookie` as its `Set-Cookie` header. The person has ten
        minutes to sign in. Keycloak sends them back to `redirect_uri`, this deployment's redirect address by default
        (see `Doorman`); another must be one the definition lists, with the same origin, else `ValueError`."""
        redirect = self._require_redirect()
        if redirect_uri is not None and redirect_uri != redirect:
            if self._listed and redirect_uri not in self._listed:
                raise ValueError(f"The redirect address {redirect_uri!r} is not one of the definition's redirect_uris.")
            if _origin(redirect_uri) != self._origin:
                raise ValueError(f"The redirect address {redirect_uri!r} is not on this deployment's origin, {self._origin}.")
            redirect = redirect_uri
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        asked = {
            "client_id": self._client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        url = f"{await self._keys.issuer()}/protocol/openid-connect/auth?{urlencode(asked)}"
        value = f"in.{state}.{verifier}.{base64.urlsafe_b64encode(redirect.encode()).rstrip(b'=').decode()}"
        return Redirect(url, f"{self._name}={value}; Max-Age={SIGN_IN_SECONDS}; {self._attributes}")

    async def finish(self, url: str, headers: Headers) -> str:
        """Finishes the sign-in Keycloak sent the browser back from, and returns the session's `Set-Cookie` value.

        `url` is the address as received; only its query is read, so a proxy that changes the scheme or the host
        changes nothing. Raises `Unauthenticated` for a sign-in this browser did not start here, or more than ten
        minutes ago, a state that does not match, an error from Keycloak or a code it refuses; `NoAccess` for a person
        who is not a member of the app. Each sign-in makes a new session, and the sign-in cannot be finished twice.
        """
        self._require_redirect()
        answer = _query(url)
        started = SIGN_IN.fullmatch(_cookie(headers, self._name) or "")
        if started is None:
            raise Unauthenticated("No sign-in was started in this browser in the last ten minutes: start again.")
        state, verifier, encoded = started.groups()
        if "error" in answer:
            code = answer["error"] if ERROR_CODE.fullmatch(answer["error"]) else "an error"
            raise Unauthenticated(f"Keycloak did not sign the person in ({code}): start again.")
        if not hmac.compare_digest(answer.get("state", "").encode(), state.encode()):
            raise Unauthenticated("The sign-in's state does not match the one this browser started: start again.")
        if not answer.get("code"):
            raise Unauthenticated("Keycloak sent no code back: start again.")
        redirect = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode(errors="replace")
        form = {"grant_type": "authorization_code", "code": answer["code"], "redirect_uri": redirect, "code_verifier": verifier}
        tokens = await self._tokens(form, "Keycloak refused the sign-in's code: start again.")
        await self._keys.verify(tokens["access_token"])
        session_id = secrets.token_urlsafe(32)
        await self._keep(_key(self._client_id, session_id), tokens)
        return f"{self._name}=s.{session_id}; {self._attributes}"

    async def user(self, method: str, headers: Headers) -> Principal:
        """The person signed in on this request.

        For any method but `GET`, `HEAD` and `OPTIONS`, the request must first come from the app's own pages: an
        `Origin` header equal to the app's origin, else `NotAllowed`, so another site cannot make changes in the
        person's name. No session, or one that ended, is `Unauthenticated`; a person no longer a member is `NoAccess`.
        The access token is renewed shortly before it expires; if Keycloak refuses, the session ends.
        """
        if method.upper() not in SAFE_METHODS:
            origins = _values(headers, "origin")
            if self._origin is None or len(origins) != 1 or _origin(origins[0]) != self._origin:
                raise NotAllowed("A change must come from the app's own pages.")
        key = self._session_key(headers)
        record = await self._record(key)
        if record["expires_at"] - RENEW_EARLY <= time.time():
            record = await self._renew(key)
        return await self._keys.verify(record["access_token"])

    async def end(self, headers: Headers) -> Redirect:
        """Signs the person out: forgets the session, ends Keycloak's, and returns Keycloak's sign-out address to send
        the browser to, with the `Set-Cookie` value that clears the cookie. Keycloak then sends the browser to the
        definition's `home_url`, when it has one. Never fails for want of a session or of Keycloak: when this process
        has not yet learned Keycloak's issuer and cannot reach it, the address is `home_url`, else the root of the
        app's own origin, else `/`, since Keycloak's sign-out page cannot be named."""
        query = {"client_id": self._client_id}
        if self._home_url:
            query["post_logout_redirect_uri"] = self._home_url
        try:
            key = self._session_key(headers)
        except Unauthenticated:
            key = None
        if key is not None:
            async with self._one_at_a_time(key):
                record = await self._kept(key)
                await self._store.delete(key)
            if record is not None:
                await self._end_at_keycloak(record["refresh_token"])
        try:
            url = f"{await self._keys.issuer()}/protocol/openid-connect/logout?{urlencode(query)}"
        except DoormanError as error:
            logger.warning("Keycloak's sign-out address is not known: %s", error.detail)
            url = self._home_url or (f"{self._origin}/" if self._origin else "/")
        return Redirect(url, f"{self._name}=; Max-Age=0; {self._attributes}")

    def _require_redirect(self) -> str:
        if self._redirect is None:
            raise ValueError("Signing in needs a redirect address: give the Doorman a Definition with redirect_uris.")
        return self._redirect

    def _session_key(self, headers: Headers) -> str:
        value = _cookie(headers, self._name)
        if value is None or not SESSION.fullmatch(value):
            raise Unauthenticated("Not signed in.")
        return _key(self._client_id, value.removeprefix("s."))

    async def _record(self, key: str) -> dict:
        kept = await self._store.get(key)
        try:
            record = json.loads(kept) if kept is not None else None
        except ValueError:
            record = None
        if not isinstance(record, dict) or not all(isinstance(record.get(name), str) for name in ("access_token", "refresh_token")):
            raise Unauthenticated("The session has ended: sign in again.")
        return record

    async def _kept(self, key: str) -> dict | None:
        try:
            return await self._record(key)
        except Unauthenticated:
            return None

    async def _renew(self, key: str) -> dict:
        """One renewal of a session at a time: a request that waited finds the tokens another just renewed. Sessions
        wait only for themselves, so one slow answer from Keycloak holds up no other person. `end` takes the same lock.

        Once Keycloak answers, renewed tokens are written back with the store's `replace`, which keeps them only if the
        session is still there, so a session another process sharing the store ended meanwhile stays ended; and a
        refusal reads the store again and leaves alone tokens another process has just renewed."""
        async with self._one_at_a_time(key):
            record = await self._record(key)
            if record["expires_at"] - RENEW_EARLY > time.time():
                return record
            form = {"grant_type": "refresh_token", "refresh_token": record["refresh_token"]}
            try:
                tokens = await self._tokens(form, "The session has ended: sign in again.")
            except Unauthenticated:
                now = await self._kept(key)
                if now is not None and now["refresh_token"] != record["refresh_token"]:
                    return now
                await self._store.delete(key)
                raise
            tokens.setdefault("refresh_token", record["refresh_token"])
            renewed = await self._keep(key, tokens, only_if_kept=True)
            if renewed is None:
                raise Unauthenticated("The session has ended: sign in again.")
            return renewed

    @asynccontextmanager
    async def _one_at_a_time(self, key: str) -> AsyncIterator[None]:
        """The session's own lock in the running event loop, kept only while someone holds it or waits for it, so the
        table never holds more than the sessions being renewed."""
        table = self._renewals.setdefault(asyncio.get_running_loop(), {})
        turn = table.setdefault(key, _Turn())
        turn.users += 1
        try:
            async with turn.lock:
                yield
        finally:
            turn.users -= 1
            if turn.users == 0:
                table.pop(key, None)

    async def _tokens(self, form: dict[str, str], refused: str) -> dict:
        """Keycloak's tokens for this grant. A refusal (400 or 401) is `Unauthenticated` with the words `refused`,
        unless it refuses the app's own credentials: that is no fault of the person's, so it is a plain `DoormanError`
        and the session is kept. Anything else that is not tokens is a `DoormanError`. Keycloak's own words are never
        repeated: they may quote what was sent."""
        response = await self._connection.send("POST", self._connection.token_url, data=form | self._credentials())
        if response.status_code in (400, 401):
            if _error_code(response) in APP_REFUSED:
                raise DoormanError(
                    response.status_code,
                    f"Keycloak refused the app's credentials for '{self._client_id}': check DOORMAN_CLIENT_SECRET "
                    "(an operator may have renewed the secret).",
                )
            raise Unauthenticated(refused)
        try:
            tokens = response.json()
        except ValueError:
            tokens = None
        if response.status_code != 200 or not isinstance(tokens, dict) or not isinstance(tokens.get("access_token"), str):
            raise DoormanError(response.status_code, "Keycloak did not answer with tokens.")
        if not isinstance(tokens.get("refresh_token", ""), str):
            raise DoormanError(response.status_code, "Keycloak did not answer with tokens.")
        return tokens

    async def _keep(self, key: str, tokens: dict, only_if_kept: bool = False) -> dict | None:
        """Kept for as long as Keycloak's session may still be renewed, or the access token lasts when it does not say.
        With `only_if_kept`, kept with the store's `replace`, only if the session is still there: else `None`."""
        lasts = _seconds(tokens.get("expires_in"), 60)
        record = {
            "access_token": tokens["access_token"],
            "refresh_token": tokens.get("refresh_token") or "",
            "expires_at": time.time() + lasts,
        }
        seconds = _seconds(tokens.get("refresh_expires_in"), lasts)
        if only_if_kept:
            return record if await self._store.replace(key, json.dumps(record), seconds) else None
        await self._store.set(key, json.dumps(record), seconds)
        return record

    async def _end_at_keycloak(self, refresh_token: str) -> None:
        if not refresh_token:
            return
        url = f"{self._connection.realm_url}/protocol/openid-connect/logout"
        try:
            response = await self._connection.send("POST", url, data={**self._credentials(), "refresh_token": refresh_token})
            if response.status_code >= 300:
                logger.warning("Keycloak refused the sign-out: %s", response.status_code)
        except DoormanError as error:
            logger.warning("Keycloak's sign-out failed: %s", error.detail)


@dataclass
class _Turn:
    """One session's lock, with how many hold it or wait for it."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    users: int = 0


def _error_code(response: object) -> str | None:
    try:
        answer = response.json()
    except ValueError:
        return None
    return answer.get("error") if isinstance(answer, dict) else None


def _key(client_id: str, session_id: str) -> str:
    """The store's key for a session: a digest, so the store never holds an ID that would work as a cookie."""
    return f"doorman-session:{client_id}:{hashlib.sha256(session_id.encode()).hexdigest()}"


def _seconds(value: object, default: float) -> int:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) and value > 0 else max(1, int(default))


def _values(headers: Headers, name: str) -> list[str]:
    """Every value of the header `name`, whatever the letter case of the names."""
    pairs = headers.items() if isinstance(headers, Mapping) else headers
    found = []
    for key, value in pairs:
        key = key.decode("latin-1") if isinstance(key, bytes) else key
        if key.lower() == name:
            found.append(value.decode("latin-1") if isinstance(value, bytes) else value)
    return found


def _cookie(headers: Headers, name: str) -> str | None:
    """The cookie's value, or `None` when there is none, or several different ones."""
    text = "; ".join(_values(headers, "cookie"))
    if len(text) > MOST_COOKIE_TEXT:
        return None
    found = {value.strip() for part in text.split(";") for key, eq, value in [part.partition("=")] if eq and key.strip() == name}
    return found.pop() if len(found) == 1 else None


def _query(url: str) -> dict[str, str]:
    """The query's parameters; one given twice is refused, so no reader can see another value than this one."""
    try:
        parsed = parse_qs(urlsplit(url).query, keep_blank_values=True, max_num_fields=20)
    except ValueError:
        raise Unauthenticated("The sign-in's answer could not be read: start again.") from None
    if any(len(values) != 1 for values in parsed.values()):
        raise Unauthenticated("The sign-in's answer names a parameter twice: start again.")
    return {name: values[0] for name, values in parsed.items()}


def _origin(address: str) -> str | None:
    """`scheme://host[:port]`, in lower case and without the scheme's default port; `None` for no valid origin."""
    try:
        parts = urlsplit(address.strip())
        port = parts.port
    except ValueError:
        return None
    scheme, host = parts.scheme.lower(), parts.hostname
    if scheme not in ("http", "https") or not host:
        return None
    host = f"[{host}]" if ":" in host else host
    return f"{scheme}://{host}" + ("" if port is None or port == {"http": 80, "https": 443}[scheme] else f":{port}")
