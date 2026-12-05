"""How the SDK reaches doorman and Keycloak: an HTTP client for each event loop, tokens kept until shortly before they
expire, one more try after a cut-off, and `DoormanError` for every refusal."""

import asyncio
import math
import time
import weakref
from collections.abc import Callable

import httpx

from doorman_client.errors import DoormanError

RENEW_EARLY = 30.0
"""Seconds before its expiry that a token is fetched again, so none expires on the way."""
AFTER_THE_SECOND = 0.05
CUT_OFF = "cut-off"
"""Words of doorman's refusal of a change made on a token issued before the app's last cut-off."""
PART_WAY = "stopped part-way"
"""Words of doorman's answer to a call with lists that failed after it had begun to change things."""


class Connection:
    """One HTTP client for each event loop that uses it, so one object serves code that calls `asyncio.run` again and
    again (a script, a worker, a synchronous framework) as well as a long-running loop."""

    def __init__(self, doorman_url: str, realm_url: str, timeout: float, transport: httpx.AsyncBaseTransport | None):
        self.doorman_url, self.realm_url = doorman_url.rstrip("/"), realm_url.rstrip("/")
        self.token_url = f"{self.realm_url}/protocol/openid-connect/token"
        self._timeout, self._transport = timeout, transport
        self._clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = weakref.WeakKeyDictionary()
        self._locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()

    def http(self) -> httpx.AsyncClient:
        """The running loop's client, made on first use."""
        loop = asyncio.get_running_loop()
        if loop not in self._clients:
            self._clients[loop] = httpx.AsyncClient(timeout=httpx.Timeout(self._timeout, connect=5.0), transport=self._transport)
        return self._clients[loop]

    def lock(self) -> asyncio.Lock:
        """The running loop's lock, so one token is fetched at a time."""
        loop = asyncio.get_running_loop()
        if loop not in self._locks:
            self._locks[loop] = asyncio.Lock()
        return self._locks[loop]

    async def aclose(self) -> None:
        """Closes the running loop's client; those of loops that have ended are dropped."""
        loop = asyncio.get_running_loop()
        client = self._clients.pop(loop, None)
        self._clients.clear()
        if client is not None:
            await client.aclose()

    async def send(self, method: str, url: str, token: str | None = None, **options: object) -> httpx.Response:
        """A request, with `token` as its bearer token. Nothing is sent again: a request that timed out may have
        reached doorman and taken effect."""
        headers = dict(options.pop("headers", None) or {})
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        where = "Keycloak" if url.startswith(self.realm_url) else "doorman"
        try:
            return await self.http().request(method, url, headers=headers, **options)
        except httpx.HTTPError as error:
            raise DoormanError(None, f"{where} could not be reached ({type(error).__name__}).") from error


class Tokens:
    """A token from one of Keycloak's grants, kept until `RENEW_EARLY` seconds before it expires (half its life when
    that is shorter). `form` gives the grant's fields when one is needed, and raises `DoormanError` when it cannot."""

    def __init__(self, connection: Connection, form: Callable[[], dict[str, str]], who: str, fixed: str | None = None):
        self._connection, self._form, self._who = connection, form, who
        self._token, self._until, self._second = fixed, math.inf if fixed else 0.0, 0

    async def get(self) -> str:
        """The current token, fetched first if there is none or it is about to expire."""
        async with self._connection.lock():
            if self._token is None or time.monotonic() >= self._until:
                await self._fetch()
            return self._token

    def forget(self) -> None:
        """The next call fetches a new token, for instance after the secret changed."""
        self._token, self._until = None, 0.0

    async def renew_after_cut_off(self) -> None:
        """doorman refuses every token issued at or before an app's cut-off, its own second included. The cut-off was
        no later than now, so wait for the next second and drop the token if it was issued in this second or before."""
        refused = time.time()
        await asyncio.sleep(math.floor(refused) + 1 - refused + AFTER_THE_SECOND)
        async with self._connection.lock():
            if self._second <= math.floor(refused):
                self._token, self._until = None, 0.0

    async def _fetch(self) -> None:
        response = await self._connection.send("POST", self._connection.token_url, data=self._form())
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code != 200 or not isinstance(body, dict) or not isinstance(body.get("access_token"), str):
            reason = body.get("error", "no reason given") if isinstance(body, dict) else "no reason given"
            described = body.get("error_description") if isinstance(body, dict) else None
            text = f"{reason}: {described}" if isinstance(described, str) else str(reason)
            raise DoormanError(response.status_code, f"Keycloak refused {self._who} ({text}).")
        lasts = float(body.get("expires_in") or 60)
        self._token = body["access_token"]
        self._until = time.monotonic() + (lasts - RENEW_EARLY if lasts > 2 * RENEW_EARLY else lasts / 2)
        self._second = math.floor(time.time())


def refused_token(response: httpx.Response) -> bool:
    """doorman refused the token itself, before doing anything: at the door (`401`), or as a change was about to be
    written (`422` naming the cut-off). A cut-off that stopped a call with lists part-way is not one of these: some of
    its changes were made, so it is not sent again by itself."""
    if response.status_code == 401:
        return True
    detail = detail_of(response) if response.status_code == 422 else ""
    return CUT_OFF in detail and PART_WAY not in detail


def detail_of(response: httpx.Response) -> str:
    """doorman's reason, in one line: a validation error's problems are joined as `where: what`."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, list):
        problems = [p for p in detail if isinstance(p, dict)]
        return "; ".join(f"{'.'.join(str(part) for part in p.get('loc', ()))}: {p.get('msg', '')}" for p in problems)
    if isinstance(detail, str):
        return detail
    return response.reason_phrase or "No reason given."


def refusal(response: httpx.Response) -> DoormanError:
    """The `DoormanError` for a response doorman refused, with `Retry-After` when it said."""
    retry_after = response.headers.get("retry-after")
    seconds = float(retry_after) if retry_after and retry_after.replace(".", "", 1).isdigit() else None
    return DoormanError(response.status_code, detail_of(response), seconds)


def json_of(response: httpx.Response) -> dict:
    """The body as a JSON object, or a `DoormanError` saying it was not one."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise DoormanError(response.status_code, "doorman answered with something other than a JSON object.")
    return body


class AppCalls:
    """Requests to doorman on the app's own token, which is fetched with its client ID and secret."""

    def __init__(self, connection: Connection, tokens: Tokens):
        self.connection, self.tokens = connection, tokens

    async def call(self, method: str, path: str, ok: tuple[int, ...] = (200, 204), **options: object) -> httpx.Response:
        """Sends the request; after a refusal of the token (see `refused_token`), which doorman gives before acting,
        it fetches a token from a later second and sends it once more. Nothing else is sent again."""
        url = self.connection.doorman_url + path
        response = await self.connection.send(method, url, await self.tokens.get(), **options)
        if refused_token(response):
            await self.tokens.renew_after_cut_off()
            response = await self.connection.send(method, url, await self.tokens.get(), **options)
        if response.status_code not in ok:
            raise refusal(response)
        return response
