from dataclasses import dataclass

from app.modules.apps.domain.published import Definition
from app.modules.apps.domain.values import AppId


@dataclass(frozen=True)
class IssueToken:
    name: str
    """The one app name the token may register."""


@dataclass(frozen=True)
class Register:
    token: str
    definition: Definition


@dataclass(frozen=True)
class Update:
    app: AppId
    definition: Definition
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the update lands only if that is still after the app's
    cut-off, and the app still enabled, once it holds the app's lock."""


@dataclass(frozen=True)
class ReadDefinition:
    app: AppId
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the definition is read only if that is still after the
    app's cut-off, and the app still enabled."""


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
    seconds: int = 60
    """How long a window lasts: the limit is per minute, unless this says otherwise."""
    amount: int = 1
    """How much this request counts: one request, or a number of bytes."""
    counts_refused: bool = True
    """Whether a refused request still counts. A cap meant to count only what succeeds says no, and gives back
    (`GiveBack`) what it counted for a request that then failed."""


@dataclass(frozen=True)
class GiveBack:
    key: str
    window: int
    """The window's start, as `Passed` gave it: one request is given back to the window it was counted in."""
