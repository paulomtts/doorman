"""Calling an app back: a Keycloak token whose audience is the app, and the webhook `POST` itself."""

import logging
import socket
import threading
import time

import httpx

from app.kernel.errors import Unavailable

logger = logging.getLogger(__name__)

CLIENT_ID = "doorman-callbacks"
LONGEST_TOKEN_WAIT = 3.0
"""Seconds a token request may take: a claim waits for it."""
KEPT_UNTIL = 60
"""Seconds before a token ends that it stops being reused."""
LONGEST_CONNECT, LONGEST_ATTEMPT = 3.0, 10.0
"""Seconds to resolve a name, and to connect; seconds an attempt may take in all."""


class TokenRefused(Exception):
    """Keycloak answered a callback token request and gave no token: it will refuse the same request again."""


class CallbackTokenClient:
    """Tokens from Keycloak's token endpoint, as `doorman-callbacks`, each for the one app its scope names. Neither the
    secret nor a token is logged or shown."""

    def __init__(self, http: httpx.Client, base_url: str, realm: str, secret: str | None):
        """`http` must take no proxy setting from the environment when a secret is given, so the secret goes to
        Keycloak alone."""
        if secret is not None and http.trust_env:
            raise ValueError("A client that holds the callbacks secret must not take settings from the environment.")
        self._http, self._secret = http, secret
        self._url = f"{base_url}/realms/{realm}/protocol/openid-connect/token"
        self._kept: dict[str, tuple[str, float]] = {}
        self._keeping = threading.Lock()

    def token(self, app: str) -> str:
        """A token with `scope=callback-<app>`, reused until `KEPT_UNTIL` seconds before it ends. Raises `TokenRefused`
        with no secret, or when Keycloak answers with no usable token (a 4xx other than 429, or an answer that holds
        none); `Unavailable` when Keycloak does not answer in time, fails or asks to slow down."""
        if self._secret is None:
            raise TokenRefused("No callback token is asked for without the secret.")
        with self._keeping:
            kept = self._kept.get(app)
        if kept is not None and time.monotonic() < kept[1]:
            return kept[0]
        credentials = {
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": self._secret,
            "scope": f"callback-{app}",
        }
        try:
            response = self._http.post(self._url, data=credentials, timeout=LONGEST_TOKEN_WAIT)
        except httpx.HTTPError as error:
            logger.warning("Keycloak did not answer a callback token request: %s", type(error).__name__)
            raise Unavailable("Keycloak did not answer.") from None
        if response.status_code >= 500 or response.status_code == 429:
            logger.warning("Keycloak answered %s to a callback token request.", response.status_code)
            raise Unavailable(f"Keycloak answered {response.status_code}.")
        token, lasts = self._read(response)
        if token is None:
            logger.warning("Keycloak gave no callback token for %s (%s).", app, response.status_code)
            raise TokenRefused(f"Keycloak gave no callback token ({response.status_code}).")
        with self._keeping:
            self._kept[app] = (token, time.monotonic() + lasts - KEPT_UNTIL)
        return token

    def _read(self, response: httpx.Response) -> tuple[str | None, int]:
        """The token and the seconds it lasts, or None when the answer holds no usable token."""
        if not response.is_success:
            return None, 0
        try:
            body = response.json()
        except ValueError:
            return None, 0
        token, lasts = (body.get("access_token"), body.get("expires_in")) if isinstance(body, dict) else (None, None)
        if not isinstance(token, str) or not token or not isinstance(lasts, int) or isinstance(lasts, bool):
            return None, 0
        return token, lasts


class Webhooks:
    """The webhook `POST`. Given an address, it connects there and keeps the URL's name for the `Host` header, the TLS
    server name and the certificate check, so the name is never looked up a second time. An attempt has
    `LONGEST_CONNECT` seconds to connect and `LONGEST_ATTEMPT` in all, a receiver that sends its answer a byte at a time
    included; no redirect is followed and the answer's body is never read. Nothing of a URL, a token or a body is
    logged."""

    def __init__(self, http: httpx.Client | None, allow_local: bool):
        """`http` must take no proxy or certificate setting from the environment: `webhook_client()` makes one, as it
        is made on the first post when none is given, so a process that never posts makes none."""
        if http is not None and http.trust_env:
            raise ValueError("A webhook client must not take settings from the environment.")
        self._http, self.allow_local = http, allow_local
        self._making = threading.Lock()

    def resolve(self, host: str, port: int) -> tuple[str, ...]:
        """Every address the name has now, each once; none when it has none or the answer takes over `LONGEST_CONNECT`
        seconds. The lookup goes on alone after that, and its answer is dropped."""
        found: list[str] = []

        def look_up() -> None:
            try:
                answers = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
            except OSError, UnicodeError, ValueError:
                return
            found.extend(str(answer[4][0]) for answer in answers)

        lookup = threading.Thread(target=look_up, daemon=True)
        lookup.start()
        lookup.join(LONGEST_CONNECT)
        return () if lookup.is_alive() else tuple(dict.fromkeys(found))

    def post(self, url: str, address: str | None, token: str, body: bytes) -> int | None:
        """The answer's status; None when there was none in time, or the URL cannot be read or names a port out of
        range."""
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Connection": "close"}
        deadline = _Deadline(LONGEST_ATTEMPT)
        extensions: dict[str, object] = {"trace": deadline.trace}
        try:
            target = httpx.URL(url)
            if target.port is not None and not 1 <= target.port <= 65535:
                return None
            if address is not None:
                headers["Host"] = target.netloc.decode("ascii")
                extensions["sni_hostname"] = target.host
                target = target.copy_with(host=address)
            http = self._client()
            request = http.build_request(
                "POST",
                target,
                content=body,
                headers=headers,
                extensions=extensions,
                timeout=httpx.Timeout(LONGEST_ATTEMPT, connect=LONGEST_CONNECT),
            )
            with deadline:
                response = http.send(request, stream=True, follow_redirects=False)
                response.close()
        except httpx.HTTPError, httpx.InvalidURL, UnicodeError:
            return None
        return None if deadline.passed else response.status_code

    def _client(self) -> httpx.Client:
        with self._making:
            if self._http is None:
                self._http = webhook_client()
            return self._http


def webhook_client() -> httpx.Client:
    """The client a dispatcher posts webhooks with: no proxy or certificate setting taken from the environment, no
    redirect followed."""
    return httpx.Client(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(LONGEST_ATTEMPT, connect=LONGEST_CONNECT))


class _Deadline:
    """Ends an attempt once `seconds` have passed since it began. httpx bounds each read, not the whole answer, so at
    the deadline the attempt's socket is shut down, which wakes a read waiting on it; the socket is found through
    httpx's trace of the connection being made."""

    def __init__(self, seconds: float):
        self._seconds, self.passed = seconds, False
        self._sockets: list[socket.socket] = []
        self._guard = threading.Lock()
        self._timer = threading.Timer(seconds, self._end)
        self._timer.daemon = True

    def trace(self, event: str, info: dict) -> None:
        if event != "connection.connect_tcp.complete":
            return
        stream = info.get("return_value")
        found = stream.get_extra_info("socket") if stream is not None else None
        if not isinstance(found, socket.socket):
            return
        with self._guard:
            self._sockets.append(found.dup())
            if self.passed:
                self._shut(self._sockets[-1])

    def __enter__(self) -> "_Deadline":
        self._timer.start()
        return self

    def __exit__(self, *raised: object) -> None:
        self._timer.cancel()
        with self._guard:
            for held in self._sockets:
                held.close()
            self._sockets.clear()

    def _end(self) -> None:
        with self._guard:
            self.passed = True
            for held in self._sockets:
                self._shut(held)

    def _shut(self, held: socket.socket) -> None:
        try:
            held.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
