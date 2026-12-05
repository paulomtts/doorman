"""`Operator`: what doorman's operators do, on an operator's sign-in and never on an app's secret."""

import os
from datetime import datetime

import httpx

from doorman_client.definition import RegistrationToken
from doorman_client.errors import DoormanError
from doorman_client.paths import segment
from doorman_client.settings import DOORMAN_URL, REALM_URL, Settings
from doorman_client.transport import Connection, Tokens, json_of, refusal

OPERATOR_CLIENT = "doorman-operator"


class Operator:
    """An operator of doorman: issues registration tokens, disables and enables apps, and renews their secrets.

    Example:
        ```python
        operator = Operator("ops")
        issued = await operator.issue_token("notes")
        await operator.disable("notes")
        ```

    Here the password comes from `DOORMAN_OPERATOR_PASSWORD`, and `issued.token` goes to the app's developer.

    Signs in with `username` and `password` (`DOORMAN_OPERATOR`, `DOORMAN_OPERATOR_PASSWORD`) through Keycloak's
    operator client, again whenever the token is about to expire; or uses an operator's access `token` as it is. The
    password and tokens are never logged or shown, `repr` included.

    Args:
        username: The operator's Keycloak user name.
        password: Their password. Read it from a prompt or the environment, never from the command line.
        token: An operator's access token, instead of a user name and password.
        doorman_url: doorman's address. `DOORMAN_URL`, else `http://localhost:8000`.
        realm_url: Keycloak's realm. `DOORMAN_REALM_URL`, else `http://localhost:8080/realms/doorman`.
        timeout: Seconds a request may take.
        transport: An `httpx` transport, for tests.
        env_file: The `.env` file read for settings, or `None` to read none.
    """

    def __init__(
        self,
        username: str | None = None,
        password: str | None = None,
        *,
        token: str | None = None,
        doorman_url: str | None = None,
        realm_url: str | None = None,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        env_file: str | os.PathLike[str] | None = ".env",
    ):
        settings = Settings(env_file)
        self.username = settings.get("DOORMAN_OPERATOR", username)
        """The operator's user name, when signing in with one."""
        self._password = settings.get("DOORMAN_OPERATOR_PASSWORD", password) if token is None else None
        self.connection = Connection(
            settings.get("DOORMAN_URL", doorman_url, DOORMAN_URL),
            settings.get("DOORMAN_REALM_URL", realm_url, REALM_URL),
            timeout,
            transport,
        )
        self._tokens = Tokens(self.connection, self._sign_in, "the operator's sign-in", token)

    def __repr__(self) -> str:
        return f"Operator(username={self.username!r}, doorman_url={self.connection.doorman_url!r})"

    async def issue_token(self, name: str) -> RegistrationToken:
        """A one-time token that registers only the app called `name`, for its developer's `doorman register`."""
        body = json_of(await self._call("POST", "/registration-tokens", 201, json={"name": name}))
        return RegistrationToken(name, body["token"], datetime.fromisoformat(body["expires_at"]))

    async def disable(self, app: str) -> bool:
        """Stops the app: its tokens are refused from now on. Returns whether it is enabled (`False`)."""
        return json_of(await self._call("POST", f"/apps/{segment(app, 'app name')}/disable"))["enabled"]

    async def enable(self, app: str) -> bool:
        """Lets the app in again; its tokens from before are still refused. Returns whether it is enabled (`True`)."""
        return json_of(await self._call("POST", f"/apps/{segment(app, 'app name')}/enable"))["enabled"]

    async def renew_secret(self, app: str) -> str:
        """Gives the app a new secret and returns it; the old one, and every token issued with it, stops working. Hand
        it to the app (`Doorman.use_secret`, or its `DOORMAN_CLIENT_SECRET`) without printing or logging it."""
        return json_of(await self._call("POST", f"/apps/{segment(app, 'app name')}/secret"))["client_secret"]

    async def aclose(self) -> None:
        """Closes the connections of the running event loop."""
        await self.connection.aclose()

    async def __aenter__(self) -> "Operator":
        """The operator itself; signs in on the first call."""
        return self

    async def __aexit__(self, *exception: object) -> None:
        """Closes the connections."""
        await self.aclose()

    async def _call(self, method: str, path: str, ok: int = 200, **options: object) -> httpx.Response:
        """Sent once: these actions are not repeated, since one that timed out may have taken effect."""
        response = await self.connection.send(method, self.connection.doorman_url + path, await self._tokens.get(), **options)
        if response.status_code != ok:
            raise refusal(response)
        return response

    def _sign_in(self) -> dict[str, str]:
        if not (self.username and self._password):
            raise DoormanError(None, "An operator needs a token, or DOORMAN_OPERATOR and DOORMAN_OPERATOR_PASSWORD.")
        return {"grant_type": "password", "client_id": OPERATOR_CLIENT, "username": self.username, "password": self._password}
