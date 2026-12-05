import re
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from threading import Lock

from app.kernel.logic.roles import MEMBER
from app.kernel.time import Clock
from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.errors import AddressUnavailable
from app.modules.access.domain.person import Person
from app.modules.access.domain.published import Member
from app.modules.access.domain.values import UserId
from app.platform.keycloak import KeycloakAdmin

SETUP_ACTIONS = ["UPDATE_PASSWORD", "VERIFY_EMAIL"]
SETUP_LINK_SECONDS = 3 * 24 * 60 * 60
FRESH_FOR = timedelta(seconds=30)
PAGE = 100
ACCOUNT_ID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")


class KeycloakDirectory:
    """Answers for checks are kept briefly. Each (app, person) counts its role changes, so a check that fetched before a
    change does not store its answer after it."""

    def __init__(self, admin: KeycloakAdmin, clock: Clock):
        self._admin, self._clock = admin, clock
        self._seen: dict[tuple[str, str], tuple[datetime, Person]] = {}
        self._changes: Counter[tuple[str, str]] = Counter()
        self._guard = Lock()

    def find(self, email: str) -> UserId | None:
        users = self._admin.request("GET", "/users", params={"email": email, "exact": "true"}).json()
        return UserId(users[0]["id"]) if users else None

    def create(self, email: str) -> UserId:
        body = {"username": email, "email": email, "enabled": True, "requiredActions": SETUP_ACTIONS}
        response = self._admin.request("POST", "/users", json=body, accept=(409,))
        if response.status_code == 409:
            found = self.find(email)
            if found is None:
                raise AddressUnavailable()
            return found
        return UserId(response.headers["Location"].rsplit("/", 1)[-1])

    def available(self, email: str) -> bool:
        if self.find(email) is not None:
            return True
        return not self._admin.request("GET", "/users", params={"username": email, "exact": "true"}).json()

    def person(self, catalog: Catalog, user: UserId, *, fresh: bool = True) -> Person | None:
        """The ID goes into an admin URL, so anything that is not an account ID is nobody and is never sent."""
        if not ACCOUNT_ID.fullmatch(user):
            return None
        key = (catalog.app, user)
        with self._guard:
            cached, changes = self._seen.get(key), self._changes[key]
        if not fresh and cached and self._clock.now() - cached[0] < FRESH_FOR:
            return cached[1]
        response = self._admin.request("GET", f"/users/{user}", accept=(404,))
        if response.status_code == 404:
            return None
        account = response.json()
        mapped = self._admin.request("GET", self._mappings(catalog, user)).json()
        activated = account.get("emailVerified", False) and "UPDATE_PASSWORD" not in account.get("requiredActions", [])
        person = Person(user, account.get("enabled", False), activated, frozenset(role["name"] for role in mapped))
        with self._guard:
            if self._changes[key] == changes:
                self._seen[key] = (self._clock.now(), person)
        return person

    def add_roles(self, catalog: Catalog, user: UserId, roles: Iterable[str]) -> None:
        self._map("POST", catalog, user, roles)

    def remove_roles(self, catalog: Catalog, user: UserId, roles: Iterable[str]) -> None:
        self._map("DELETE", catalog, user, roles)

    def send_setup(self, catalog: Catalog, user: UserId) -> None:
        """The link always names the app, so the pages it opens carry the app's branding; it leads back to the app only
        when the app has a home address."""
        params = {"lifespan": SETUP_LINK_SECONDS, "client_id": catalog.app}
        if catalog.home_url:
            params |= {"redirect_uri": catalog.home_url}
        self._admin.request("PUT", f"/users/{user}/execute-actions-email", json=SETUP_ACTIONS, params=params)

    def members(self, catalog: Catalog) -> tuple[Member, ...]:
        found: dict[str, tuple[str | None, set[str]]] = {}
        for role in (MEMBER, *catalog.roles):
            for account in self._holders(catalog, role):
                found.setdefault(account["id"], (account.get("email"), set()))[1].add(role)
        return tuple(Member(UserId(id), email, tuple(sorted(roles))) for id, (email, roles) in found.items())

    def _holders(self, catalog: Catalog, role: str) -> Iterator[dict]:
        """Page by page, so nobody past the identity system's default page size is left out."""
        first = 0
        while True:
            params = {"first": first, "max": PAGE}
            page = self._admin.request("GET", f"/clients/{catalog.client_uuid}/roles/{role}/users", params=params).json()
            yield from page
            if len(page) < PAGE:
                return
            first += PAGE

    def _map(self, method: str, catalog: Catalog, user: UserId, roles: Iterable[str]) -> None:
        """The stored answer goes even when the change fails part-way: some of it may have been made."""
        try:
            found = [self._admin.request("GET", f"/clients/{catalog.client_uuid}/roles/{role}").json() for role in roles]
            if found:
                body = [{"id": role["id"], "name": role["name"]} for role in found]
                self._admin.request(method, self._mappings(catalog, user), json=body)
        finally:
            with self._guard:
                self._changes[(catalog.app, user)] += 1
                self._seen.pop((catalog.app, user), None)

    def _mappings(self, catalog: Catalog, user: UserId) -> str:
        return f"/users/{user}/role-mappings/clients/{catalog.client_uuid}"
