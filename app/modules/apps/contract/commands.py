from dataclasses import dataclass

from app.modules.apps.domain.published import Definition
from app.modules.apps.domain.values import AppId


@dataclass(frozen=True)
class IssueToken:
    pass


@dataclass(frozen=True)
class Register:
    token: str
    definition: Definition


@dataclass(frozen=True)
class Update:
    app: AppId
    definition: Definition


@dataclass(frozen=True)
class SetEnabled:
    app: AppId
    enabled: bool


@dataclass(frozen=True)
class RenewSecret:
    app: AppId


@dataclass(frozen=True)
class Authenticate:
    token: str


@dataclass(frozen=True)
class AuthenticateOperator:
    token: str


@dataclass(frozen=True)
class Throttle:
    key: str
    limit: int
