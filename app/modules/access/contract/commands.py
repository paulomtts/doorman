from dataclasses import dataclass

from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import UserId


@dataclass(frozen=True)
class Invite:
    app: str
    email: str
    roles: tuple[str, ...] = ()


@dataclass(frozen=True)
class AddRoles:
    app: str
    user: UserId
    roles: tuple[str, ...]


@dataclass(frozen=True)
class RemoveRoles:
    app: str
    user: UserId
    roles: tuple[str, ...]


@dataclass(frozen=True)
class RegisterResource:
    app: str
    resource: Resource


@dataclass(frozen=True)
class DeleteResource:
    app: str
    resource: Resource


@dataclass(frozen=True)
class GrantRole:
    app: str
    resource: Resource
    user: UserId
    role: str


@dataclass(frozen=True)
class RevokeRole:
    app: str
    resource: Resource
    user: UserId
    role: str


@dataclass(frozen=True)
class Check:
    app: str
    user: UserId
    permission: str
    resource: Resource
