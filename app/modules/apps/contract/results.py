from dataclasses import dataclass
from datetime import datetime

from app.modules.apps.domain.values import AppId


@dataclass(frozen=True)
class Issued:
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class Registered:
    app: AppId
    secret: str


@dataclass(frozen=True)
class Updated:
    pass


@dataclass(frozen=True)
class Switched:
    enabled: bool


@dataclass(frozen=True)
class Renewed:
    secret: str


@dataclass(frozen=True)
class Admitted:
    app: AppId


@dataclass(frozen=True)
class Allowed:
    pass


@dataclass(frozen=True)
class Passed:
    pass


@dataclass(frozen=True)
class TokenInvalid:
    pass


@dataclass(frozen=True)
class Invalid:
    reason: str


@dataclass(frozen=True)
class Taken:
    pass


@dataclass(frozen=True)
class InUse:
    reason: str


@dataclass(frozen=True)
class Missing:
    pass


@dataclass(frozen=True)
class Refused:
    pass


@dataclass(frozen=True)
class Limited:
    pass


@dataclass(frozen=True)
class Unreachable:
    pass


IssueTokenResult = Issued
RegisterResult = Registered | TokenInvalid | Invalid | Taken | Unreachable
UpdateResult = Updated | Missing | Invalid | InUse | Unreachable
SetEnabledResult = Switched | Missing | Unreachable
RenewSecretResult = Renewed | Missing | Unreachable
AuthenticateResult = Admitted | Refused | Unreachable
AuthenticateOperatorResult = Allowed | Refused | Unreachable
ThrottleResult = Passed | Limited
