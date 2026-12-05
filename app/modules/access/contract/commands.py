from dataclasses import dataclass

from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import UserId


@dataclass(frozen=True)
class Invite:
    app: str
    email: str
    roles: tuple[str, ...] = ()
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class AddRoles:
    app: str
    user: UserId
    roles: tuple[str, ...]
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class RemoveRoles:
    app: str
    user: UserId
    roles: tuple[str, ...]
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class RegisterResource:
    app: str
    resource: Resource
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class DeleteResource:
    app: str
    resource: Resource
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class GrantRole:
    app: str
    resource: Resource
    user: UserId
    role: str
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class RevokeRole:
    app: str
    resource: Resource
    user: UserId
    role: str
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class InviteEach:
    """Several addresses, each invited as `Invite` would invite it, with the same roles."""

    app: str
    emails: tuple[str, ...]
    roles: tuple[str, ...] = ()
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: each change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class RemoveMembers:
    """Several people, each removed from the app as removing `member` would remove them."""

    app: str
    users: tuple[UserId, ...]
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: each change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class RegisterResources:
    """Several items of one type, each registered as `RegisterResource` would; with an `owner`, also each granted
    `role` to that person as `GrantRole` would."""

    app: str
    kind: str
    ids: tuple[str, ...]
    owner: UserId | None = None
    role: str | None = None
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: each change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class DeleteResources:
    """Several items of one type, each deleted as `DeleteResource` would."""

    app: str
    kind: str
    ids: tuple[str, ...]
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: each change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class GrantRoles:
    """Every role to every person on one item, each as `GrantRole` would."""

    app: str
    resource: Resource
    users: tuple[UserId, ...]
    roles: tuple[str, ...]
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: each change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class RevokeRoles:
    """Every role from every person on one item, each as `RevokeRole` would."""

    app: str
    resource: Resource
    users: tuple[UserId, ...]
    roles: tuple[str, ...]
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: each change lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class Check:
    app: str
    user: UserId
    permission: str
    resource: Resource


@dataclass(frozen=True)
class CheckEach:
    """Several permissions on one item, each answered as `Check` would answer it."""

    app: str
    user: UserId
    permissions: tuple[str, ...]
    resource: Resource


@dataclass(frozen=True)
class ListAllowed:
    """The app's registered items of one type on which the person has the permission: exactly those a check would
    allow, one page at a time."""

    app: str
    user: UserId
    permission: str
    resource_type: str
    after: str | None = None
    """Where the page starts: the `next` of the page before it, or None for the first page."""
    limit: int = 100


@dataclass(frozen=True)
class ListMembers:
    app: str


@dataclass(frozen=True)
class ListGrants:
    app: str
