"""`doorman.items`: what the app protects, who holds a role on it, and who may do what."""

import logging
from collections.abc import AsyncIterator, Iterable, Sequence
from dataclasses import dataclass
from typing import overload

from doorman_client.errors import DoormanError
from doorman_client.paths import item_type, listed, segment, several, user_id, within
from doorman_client.principal import Principal
from doorman_client.transport import AppCalls, json_of

MOST_A_PAGE = 100
MOST_PERMISSIONS = 20
logger = logging.getLogger("doorman_client")


@dataclass(frozen=True)
class Grant:
    """A role one person holds on one item."""

    item_type: str
    item_id: str
    user_id: str
    role: str


class Permissions(dict[str, bool]):
    """What `Items.can` answers for a list of permissions: each permission asked, with whether it is held. It reads as
    a `dict[str, bool]` (`may["note:read"]`, `.items()`, equal to a plain dict with the same answers), but its truth is
    `True` only when every permission asked for is held, and at least one was asked: `if may:` never passes on a
    partial answer.

    Example:
        ```python
        may = await doorman.items.can(user, ["note:read", "note:share"], note_id)
        if may: ...                # holds both
        if may["note:share"]: ...  # holds this one
        ```
    """

    def __bool__(self) -> bool:
        return bool(len(self)) and all(value is True for value in self.values())

    def __repr__(self) -> str:
        return f"Permissions({dict.__repr__(self)})"


class Items:
    """Items are things of the types the app declared (`note`, `invoice`), each known to doorman by its type and ID.
    A check on an item doorman does not know is refused, so register each one first. Users are given as a `Principal`
    or a user ID."""

    def __init__(self, calls: AppCalls):
        self._calls = calls

    async def register(self, type: str, id: str | Iterable[str], *, owner: Principal | str | None = None, role: str | None = None) -> None:
        """Makes the item known to doorman; registering it again changes nothing. With `owner` and `role`, also grants
        that role to that person, in the same request: doorman checks everything first, and a refusal changes nothing.

        doorman gives the owner the role only on an item that is new, or has no grants at all (an earlier call that
        stopped part-way), or on which the owner already holds that role, so the same call sent again is safe. An item
        someone else already holds a role on is refused with a 409 (`DoormanError`) and nothing changes: registering
        never hands the owner someone else's item, and never deletes anything.

        Given a list of up to 100 IDs, registers them all in one request, `owner` and `role` applying to each. One ID
        doorman would refuse refuses them all and nothing changes.

        Example:
            ```python
            await doorman.items.register("note", note.id, owner=user, role="owner")
            await doorman.items.register("note", [first.id, second.id], owner=user, role="owner")
            ```
        """
        if owner is not None and role is None:
            raise ValueError("Give the role the owner gets on the item.")
        if not several(id) and owner is None:
            await self._calls.call("PUT", f"/resources/{segment(type, 'item type')}/{segment(id, 'item ID')}")
            return
        ids = _ids(id if several(id) else [id])
        body: dict[str, object] = {"ids": list(ids)}
        if owner is not None:
            owner_id = user_id(owner)
            segment(owner_id, "user ID")
            segment(role, "role")
            body |= {"owner": owner_id, "role": role}
        await self._calls.call("POST", f"/resources/{segment(type, 'item type')}/register", json=body)

    async def delete(self, type: str, id: str | Iterable[str]) -> None:
        """Forgets the item and every grant on it. Given a list of up to 100 IDs, deletes them all in one request: every
        one must be registered, else none is deleted."""
        if several(id):
            body = {"ids": list(_ids(id))}
            await self._calls.call("POST", f"/resources/{segment(type, 'item type')}/delete", json=body)
            return
        await self._calls.call("DELETE", f"/resources/{segment(type, 'item type')}/{segment(id, 'item ID')}")

    async def grant(self, type: str, id: str, user: Principal | str | Iterable[Principal | str], role: str | Iterable[str]) -> None:
        """Gives `user` the `role` on the item. The person must be a member, and the role must permit something on
        the item's type.

        Given lists of people, roles or both, gives every person every role on the item in one request, at most 100
        people times roles. doorman checks every one first: one it would refuse refuses them all and nothing changes.

        Example:
            ```python
            await doorman.items.grant("note", note_id, [ana, bo], ["reader", "commenter"])
            ```
        """
        if several(user) or several(role):
            await self._calls.call("POST", self._grants_path(type, id, "grant"), json=_people_and_roles(user, role))
            return
        await self._calls.call("PUT", self._grant_path(type, id, user, role))

    async def revoke(self, type: str, id: str, user: Principal | str | Iterable[Principal | str], role: str | Iterable[str]) -> None:
        """Takes the `role` on the item from `user`. Given lists of people, roles or both, takes every role from every
        person on the item in one request, at most 100 people times roles."""
        if several(user) or several(role):
            await self._calls.call("POST", self._grants_path(type, id, "revoke"), json=_people_and_roles(user, role))
            return
        await self._calls.call("DELETE", self._grant_path(type, id, user, role))

    @overload
    async def can(self, user: Principal | str, permission: str, id: str) -> bool: ...
    @overload
    async def can(self, user: Principal | str, permission: Sequence[str], id: str) -> Permissions: ...

    async def can(self, user: Principal | str, permission: str | Sequence[str], id: str) -> bool | Permissions:
        """Whether `user` has `permission` (`"note:read"`) on the item of that type with this ID.

        Given a list of 1 to 20 permissions of one type, answers each in one request, as `Permissions`: true only when
        every one is held, and readable as `{"note:read": True, "note:share": False}`.

        Example:
            ```python
            if await doorman.items.can(user, "note:read", note_id): ...
            may = await doorman.items.can(user, ["note:read", "note:share"], note_id)
            ```

        Anything but a clear yes is `False`: an error or a timeout never grants access (with a list, every answer is
        `False`), and its reason is logged by the `doorman_client` logger. A permission that is not `type:action`, or a
        list that is empty, too long or of several types, raises `ValueError` before anything is sent. doorman allows
        each app 600 checks a minute; a list counts as one. Use `Doorman.require` to get the reason as an exception.
        """
        several = not isinstance(permission, str)
        asked = permissions_asked(permission) if several else (permission,)
        item_type(asked[0])
        try:
            return await self.ask(user, permission if not several else list(asked), id)
        except DoormanError as error:
            logger.warning("permission check failed: %s", error)
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            logger.warning("permission check failed: %s", type(error).__name__)
        return Permissions(dict.fromkeys(asked, False)) if several else False

    @overload
    async def ask(self, user: Principal | str, permission: str, id: str) -> bool: ...
    @overload
    async def ask(self, user: Principal | str, permission: Sequence[str], id: str) -> Permissions: ...

    async def ask(self, user: Principal | str, permission: str | Sequence[str], id: str) -> bool | Permissions:
        """Like `can`, but a failure raises `DoormanError` instead of answering `False`."""
        if isinstance(permission, str):
            body = {"user_id": user_id(user), "permission": permission, "resource_type": item_type(permission), "resource_id": id}
            return json_of(await self._calls.call("POST", "/check", json=body)).get("allowed") is True
        asked = permissions_asked(permission)
        body = {"user_id": user_id(user), "permission": list(asked), "resource_type": item_type(asked[0]), "resource_id": id}
        answers = json_of(await self._calls.call("POST", "/check", json=body)).get("allowed")
        if not isinstance(answers, dict) or any(not isinstance(answers.get(name), bool) for name in asked):
            raise DoormanError(None, "doorman did not answer every permission asked.")
        return Permissions({name: answers[name] is True for name in asked})

    async def visible_to(self, user: Principal | str, permission: str, *, page_size: int = MOST_A_PAGE) -> AsyncIterator[str]:
        """The IDs of the registered items of the permission's type on which `user` has `permission`, exactly as `can`
        would answer each. Every page is fetched in turn; a page may be short, or empty, and still have a next one.

        Example:
            ```python
            readable = [note_id async for note_id in doorman.items.visible_to(user, "note:read")]
            ```

        Each page counts as a check.
        """
        if not 1 <= page_size <= MOST_A_PAGE:
            raise ValueError(f"page_size is from 1 to {MOST_A_PAGE}.")
        kind, after, seen = item_type(permission), None, set()
        while True:
            body = {"user_id": user_id(user), "permission": permission, "resource_type": kind, "after": after, "limit": page_size}
            page = json_of(await self._calls.call("POST", "/check/list", json=body))
            for found in page["resource_ids"]:
                yield found
            after = page.get("next")
            if after is None:
                return
            if after in seen:
                raise DoormanError(None, "doorman returned the same page twice; the listing was stopped.")
            seen.add(after)

    async def grants(self) -> list[Grant]:
        """Every grant of the app's, read at once. doorman allows 10 listings a minute for each app."""
        rows = json_of(await self._calls.call("GET", "/grants"))["grants"]
        return [Grant(row["resource_type"], row["resource_id"], row["user_id"], row["role"]) for row in rows]

    @staticmethod
    def _grants_path(type: str, id: str, action: str) -> str:
        return f"/resources/{segment(type, 'item type')}/{segment(id, 'item ID')}/{action}"

    @staticmethod
    def _grant_path(type: str, id: str, user: Principal | str, role: str) -> str:
        return (
            f"/resources/{segment(type, 'item type')}/{segment(id, 'item ID')}"
            f"/grants/{segment(user_id(user), 'user ID')}/{segment(role, 'role')}"
        )


def permissions_asked(permissions: Sequence[str]) -> tuple[str, ...]:
    """The permissions asked for, each once, in order: 1 to `MOST_PERMISSIONS` of one item type."""
    if isinstance(permissions, str):
        item_type(permissions)
    asked = tuple(dict.fromkeys(permissions))
    if not 1 <= len(asked) <= MOST_PERMISSIONS:
        raise ValueError(f"Ask about 1 to {MOST_PERMISSIONS} permissions at once.")
    if len({item_type(permission) for permission in asked}) != 1:
        raise ValueError("Permissions asked together must all be of one type, about one item.")
    return asked


def _ids(ids: Iterable[str]) -> tuple[str, ...]:
    """Item IDs from a list, each once, each checked as the single calls check one."""
    found = tuple(dict.fromkeys(listed(ids, "item ID")))
    for id in found:
        segment(id, "item ID")
    within(len(found))
    return found


def _people_and_roles(users: object, roles: object) -> dict[str, list[str]]:
    """The body of a grant or revocation with lists: each person and role once, at most `MOST_CHANGES` pairs."""
    people = (user_id(users),) if not several(users) else tuple(dict.fromkeys(user_id(user) for user in listed(users, "person")))
    named = (roles,) if not several(roles) else tuple(dict.fromkeys(listed(roles, "role")))
    for person in people:
        segment(person, "user ID")
    for role in named:
        segment(role, "role")
    within(len(people) * len(named))
    return {"user_ids": list(people), "roles": list(named)}
