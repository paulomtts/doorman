"""`Doorman`: everything an app does with doorman, from one object."""

import logging
import os
from collections.abc import Sequence
from types import TracebackType

import httpx

from doorman_client.credits import Credits
from doorman_client.definition import Definition, Registration
from doorman_client.definitions import Definitions
from doorman_client.deliveries import Deliveries
from doorman_client.errors import DoormanError, NotAllowed, Unauthenticated
from doorman_client.items import Items, permissions_asked
from doorman_client.jobs import Events, Jobs
from doorman_client.keys import Keys
from doorman_client.members import Members
from doorman_client.paths import item_type
from doorman_client.principal import Principal
from doorman_client.sending import Logs
from doorman_client.sessions import Sessions
from doorman_client.settings import DOORMAN_URL, REALM_URL, SECRET, Settings
from doorman_client.stores import MemoryStore, Store
from doorman_client.transport import AppCalls, Connection, Tokens, json_of, refusal

logger = logging.getLogger("doorman_client")


class Doorman:
    """An app's way to doorman. Make one per app, at start-up, and share it: it keeps its tokens and connections.

    Example:
        ```python
        doorman = Doorman(Definition(
            name="notes",
            redirect_uris=["http://localhost:9100/callback"],
            resources={"note": ["read", "write"]},
            roles={"editor": ["note:read", "note:write"]},
        ))

        user = await doorman.require(token, "note:read", note_id)
        await doorman.items.register("note", note.id, owner=user, role="editor")
        ```

    Settings left out are read from the environment, then from `.env` (see `doorman_client.settings`). Every method is
    async; from synchronous code, `asyncio.run(...)` each call: one `Doorman` works across event loops.
    Use it as `async with Doorman(...) as doorman:` to close its connections at the end and to be warned at start-up
    when the code's definition and doorman's differ.

    Args:
        definition: The app as it declares itself; needed to register and update, and it names the app.
        client_id: The app's name, when there is no definition. `DOORMAN_CLIENT_ID`.
        client_secret: The app's secret. `DOORMAN_CLIENT_SECRET`, which `doorman register` writes to `.env`.
        doorman_url: doorman's address. `DOORMAN_URL`, else `http://localhost:8000`.
        realm_url: Keycloak's realm. `DOORMAN_REALM_URL`, else `http://localhost:8080/realms/doorman`.
        issuer: The issuer tokens name. `DOORMAN_ISSUER`, else what the realm publishes.
        timeout: Seconds a request may take.
        transport: An `httpx` transport, for tests.
        env_file: The `.env` file read for settings, or `None` to read none.
        store: Where `sessions` keeps signed-in people's tokens: a `MemoryStore` unless given; several processes need
            a shared one.
        redirect_uri: This deployment's redirect address, where `sessions` sends people back to: one of the
            definition's `redirect_uris`. `DOORMAN_REDIRECT_URI`, else the definition's first. The session cookie's
            name, its `Secure` flag and the origin changes must come from all follow from it, so a definition listing a
            local and a public address is served as two deployments, each naming its own.
    """

    def __init__(
        self,
        definition: Definition | None = None,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        doorman_url: str | None = None,
        realm_url: str | None = None,
        issuer: str | None = None,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        env_file: str | os.PathLike[str] | None = ".env",
        store: Store | None = None,
        redirect_uri: str | None = None,
    ):
        settings = Settings(env_file)
        name = settings.get("DOORMAN_CLIENT_ID", client_id, definition.name if definition else None)
        if name is None:
            raise ValueError("Name the app: give a Definition, client_id, or set DOORMAN_CLIENT_ID.")
        self.client_id: str = name
        """The app's name and client ID."""
        self._secret = settings.get(SECRET, client_secret)
        self._definition = definition
        self.connection = Connection(
            settings.get("DOORMAN_URL", doorman_url, DOORMAN_URL),
            settings.get("DOORMAN_REALM_URL", realm_url, REALM_URL),
            timeout,
            transport,
        )
        self._tokens = Tokens(self.connection, self._credentials, f"the app's credentials for '{name}'")
        self._keys = Keys(self.connection, name, settings.get("DOORMAN_ISSUER", issuer))
        calls = AppCalls(self.connection, self._tokens)
        self.items = Items(calls)
        """Items, grants and permission checks: `Items`."""
        self.members = Members(calls)
        """Invitations, app-wide roles, removal and the member list: `Members`."""
        self.definition = Definitions(calls, definition)
        """The definition doorman holds: `Definitions`."""
        self.logs = Logs(calls)
        """Log lines sent from code: `Logs`."""
        self.credits = Credits(calls)
        """Named balances of credits, taken, given back and charged: `Credits`."""
        self.jobs = Jobs(calls)
        """Jobs sent to other apps: `Jobs`."""
        self.events = Events(calls)
        """Events published and subscribed to: `Events`."""
        self.deliveries = Deliveries(self._keys, calls)
        """Jobs and events doorman delivers to this app, checked as they arrive, and what became of those it sent:
        `Deliveries`."""
        redirects, home = (definition.redirect_uris, definition.home_url) if definition else ((), None)
        store = MemoryStore() if store is None else store
        redirect = settings.get("DOORMAN_REDIRECT_URI", redirect_uri)
        self.sessions = Sessions(self.connection, self._keys, name, self._person_credentials, redirects, home, store, redirect)
        """Signing people in and out: `Sessions`."""

    @property
    def doorman_url(self) -> str:
        """doorman's address, as used."""
        return self.connection.doorman_url

    @property
    def realm_url(self) -> str:
        """Keycloak's realm address, as used."""
        return self.connection.realm_url

    @property
    def has_secret(self) -> bool:
        """Whether this `Doorman` holds the app's secret, so it can act as the app."""
        return self._secret is not None

    def __repr__(self) -> str:
        return f"Doorman(client_id={self.client_id!r}, doorman_url={self.doorman_url!r})"

    async def verify(self, token: str) -> Principal:
        """The person a person's access token speaks for.

        Raises `Unauthenticated` (401) for a token that is not a valid access token issued to this app, and `NoAccess`
        (403) for a person who is not a member of it. Neither check can be turned off. The person's ID is then on
        every line `JsonFormatter` writes in this context.
        """
        return await self._keys.verify(token)

    async def require(self, token: str | Principal, permission: str | Sequence[str], id: str) -> Principal:
        """The person `token` speaks for, if doorman allows them `permission` on the item with this ID. Given a
        `Principal` instead, such as `sessions.user` returns, it only asks doorman. It never takes a user ID: ask about
        one with `items.can`.

        Given a list of 1 to 20 permissions of one type, every one must be held, asked in one request. An empty list
        is a `ValueError`, never a pass.

        Example:
            ```python
            user = await doorman.require(token, "note:write", note_id)
            await doorman.require(user, ["note:read", "note:share"], note_id)
            ```

        Raises `Unauthenticated` (401), `NoAccess` (403), or `NotAllowed` (403) when doorman says no or refuses the
        question (an item it does not know, a permission the type lacks); `DoormanError` when doorman could not answer.
        Anything but a clear yes raises.
        """
        if isinstance(permission, str):
            item_type(permission)
            asked = (permission,)
        else:
            asked = permissions_asked(permission)
        if isinstance(token, str) and "." not in token:
            raise Unauthenticated(
                "require takes a person's access token or a Principal, not a user ID: "
                "to ask about a user ID, use doorman.items.can(user_id, permission, id)."
            )
        user = token if isinstance(token, Principal) else await self.verify(token)
        try:
            allowed = await self.items.ask(user, permission if isinstance(permission, str) else list(asked), id)
        except DoormanError as refused:
            if refused.status == 422:
                raise NotAllowed(refused.detail) from refused
            raise
        held = {asked[0]: allowed} if isinstance(allowed, bool) else allowed
        missing = [name for name in asked if held.get(name) is not True]
        if missing:
            raise NotAllowed(f"Not allowed: {', '.join(missing)} on this {item_type(asked[0])}.")
        return user

    async def register(self, token: str) -> Registration:
        """Registers the definition with the operator's one-time `token`, and keeps the secret for the calls that follow.

        Returns the `Registration`; store its secret where the app reads `DOORMAN_CLIENT_SECRET`. `doorman register`
        on the command line does this and writes it to `.env`. doorman allows 10 registrations a minute from one
        address.
        """
        if self._definition is None:
            raise ValueError("Registering needs a Definition: make the Doorman with one.")
        if self._secret is not None:
            raise DoormanError(None, "This Doorman already holds a client secret: the app is registered already.")
        url = f"{self.doorman_url}/apps"
        response = await self.connection.send("POST", url, token, json=self._definition.to_json())
        if response.status_code != 201:
            raise refusal(response)
        body = json_of(response)
        self.use_secret(body["client_secret"])
        return Registration(body["client_id"], body["client_secret"])

    def use_secret(self, secret: str) -> None:
        """Acts as the app with this secret from now on, for instance after an operator renewed it."""
        self._secret = secret
        self._tokens.forget()

    async def health(self) -> bool:
        """Whether doorman answers that it is up. Never raises: the reason for a `False` is logged."""
        try:
            response = await self.connection.send("GET", f"{self.doorman_url}/health")
            if response.status_code == 200 and json_of(response).get("status") == "ok":
                return True
            logger.warning("doorman is not healthy: %s", response.status_code)
        except DoormanError as error:
            logger.warning("doorman is not healthy: %s", error)
        return False

    async def aclose(self) -> None:
        """Closes the connections of the running event loop."""
        await self.connection.aclose()

    async def __aenter__(self) -> "Doorman":
        """Warns, through the `doorman_client` logger, when the code's definition and doorman's differ; never fails."""
        if self._definition is not None and self._secret is not None:
            try:
                if not await self.definition.matches():
                    logger.warning("the definition in the code differs from doorman's: run `doorman update` to send it")
            except (DoormanError, KeyError, TypeError, ValueError) as error:
                logger.warning("could not compare the definition with doorman's: %s", error)
        return self

    async def __aexit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> None:
        """Closes the connections."""
        await self.aclose()

    def _person_credentials(self) -> dict[str, str]:
        """The app's client ID and secret, sent with a person's grant."""
        return {name: value for name, value in self._credentials().items() if name != "grant_type"}

    def _credentials(self) -> dict[str, str]:
        if self._secret is None:
            raise DoormanError(None, f"No secret for '{self.client_id}': set {SECRET} (`doorman register` writes it to .env).")
        return {"grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self._secret}
