"""`doorman.members`: who belongs to the app, with which app-wide roles."""

import builtins
from collections.abc import Iterable
from dataclasses import dataclass
from typing import overload

from doorman_client.errors import DoormanError
from doorman_client.paths import listed, segment, several, user_id, within
from doorman_client.principal import Principal
from doorman_client.transport import AppCalls, json_of

MEMBER = "member"


@dataclass(frozen=True)
class Member:
    """A person holding at least one of the app's roles."""

    user_id: str
    email: str
    roles: frozenset[str]


class Members:
    """People and their app-wide roles. Everyone invited holds `member`; taking `member` away removes the person from
    the app, with every role and grant they hold in it. Users are given as a `Principal` or a user ID."""

    def __init__(self, calls: AppCalls):
        self._calls = calls

    @overload
    async def invite(self, email: str, roles: str | Iterable[str] = ()) -> str: ...
    @overload
    async def invite(self, email: Iterable[str], roles: str | Iterable[str] = ()) -> dict[str, str]: ...

    async def invite(self, email: str | Iterable[str], roles: str | Iterable[str] = ()) -> str | dict[str, str]:
        """Makes the person at `email` a member, with these app-wide roles too, and returns their user ID. An account
        that never finished its setup is emailed a setup link; an active one is not emailed.

        Given a list of up to 100 addresses, invites each in one request, with the same roles, and returns
        `{email: user_id}`. doorman checks every address first: one it would refuse refuses them all and nothing is
        sent.

        Example:
            ```python
            user_id = await doorman.members.invite("ana@example.com", ["editor"])
            user_ids = await doorman.members.invite(["ana@example.com", "bo@example.com"], "editor")
            ```

        doorman allows 3 invitations a minute and 10 a day to one inbox, and 200 a day, for each app; each address of
        a list counts.
        """
        named = _roles([roles] if not several(roles) else roles)
        if not several(email):
            body = json_of(await self._calls.call("POST", "/invitations", json={"email": email, "roles": named}))
            return body["user_id"]
        addresses = tuple(dict.fromkeys(listed(email, "address")))
        if not all(isinstance(address, str) for address in addresses):
            raise ValueError("Give each address as text.")
        within(len({address.lower() for address in addresses}))
        body = json_of(await self._calls.call("POST", "/invitations", json={"email": list(addresses), "roles": named}))
        users = body.get("user_ids")
        if not isinstance(users, dict) or any(not isinstance(users.get(address), str) for address in addresses):
            raise DoormanError(None, "doorman did not answer every address invited.")
        return {address: users[address] for address in addresses}

    async def add_role(self, user: Principal | str, role: str | Iterable[str]) -> None:
        """Gives a member one of the app's roles. Given a list of up to 100, gives them all in one request: a failure
        of that request says it stopped part-way, and sending it again is safe."""
        if several(role):
            await self._calls.call("POST", self._roles_path(user, "add"), json={"roles": _roles(role)})
            return
        await self._calls.call("PUT", self._role_path(user, role))

    async def remove_role(self, user: Principal | str, role: str | Iterable[str]) -> None:
        """Takes one of the app's roles from a person. Given a list of up to 100, takes them all in one request."""
        if several(role):
            await self._calls.call("POST", self._roles_path(user, "remove"), json={"roles": _roles(role)})
            return
        await self._calls.call("DELETE", self._role_path(user, role))

    async def remove(self, user: Principal | str | Iterable[Principal | str]) -> None:
        """Removes the person from the app: their `member` role, every other role and every grant they hold in it.
        Given a list of up to 100 people, removes each in one request."""
        if not several(user):
            await self.remove_role(user, MEMBER)
            return
        people = tuple(dict.fromkeys(user_id(person) for person in listed(user, "person")))
        for person in people:
            segment(person, "user ID")
        within(len(people))
        await self._calls.call("POST", "/members/remove", json={"user_ids": list(people)})

    async def list(self) -> builtins.list[Member]:
        """Everyone holding one of the app's roles, read at once. doorman allows 10 listings a minute for each app."""
        rows = json_of(await self._calls.call("GET", "/members"))["members"]
        return [Member(row["user_id"], row["email"], frozenset(row["roles"])) for row in rows]

    @staticmethod
    def _roles_path(user: Principal | str, action: str) -> str:
        return f"/users/{segment(user_id(user), 'user ID')}/roles/{action}"

    @staticmethod
    def _role_path(user: Principal | str, role: str) -> str:
        return f"/users/{segment(user_id(user), 'user ID')}/roles/{segment(role, 'role')}"


def _roles(roles: Iterable[str]) -> list[str]:
    named = tuple(dict.fromkeys(listed(roles, "role")))
    for role in named:
        segment(role, "role")
    within(len(named))
    return list(named)
