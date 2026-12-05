from dataclasses import dataclass
from datetime import datetime

from app.modules.apps.domain.published import Definition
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
class DefinitionRead:
    definition: Definition
    """What the app last registered or updated successfully."""


@dataclass(frozen=True)
class Switched:
    enabled: bool


@dataclass(frozen=True)
class Renewed:
    secret: str


@dataclass(frozen=True)
class Admitted:
    app: AppId
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: changes are checked against the cut-off again when they
    are written."""


@dataclass(frozen=True)
class Allowed:
    pass


@dataclass(frozen=True)
class Passed:
    window: int = 0
    """The start of the window the request was counted in, in epoch seconds."""


@dataclass(frozen=True)
class GivenBack:
    pass


@dataclass(frozen=True)
class TokenInvalid:
    pass


@dataclass(frozen=True)
class Invalid:
    reason: str


@dataclass(frozen=True)
class Taken:
    reason: str = "That app name is already taken."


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
    retry_after: int
    """Seconds until the window ends."""


@dataclass(frozen=True)
class Unreachable:
    pass


IssueTokenResult = Issued | Invalid | Taken
RegisterResult = Registered | TokenInvalid | Invalid | Taken | Unreachable
UpdateResult = Updated | Missing | Invalid | InUse | Refused | Unreachable
ReadDefinitionResult = DefinitionRead | Missing | Refused
SetEnabledResult = Switched | Missing | Unreachable
RenewSecretResult = Renewed | Missing | Unreachable
AuthenticateResult = Admitted | Refused | Unreachable
AuthenticateOperatorResult = Allowed | Refused | Unreachable
ThrottleResult = Passed | Limited
GiveBackResult = GivenBack
