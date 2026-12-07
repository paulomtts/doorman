from collections.abc import Mapping
from dataclasses import dataclass

from app.modules.credits.domain.published import Balance


@dataclass(frozen=True)
class Created:
    pass


@dataclass(frozen=True)
class Taken:
    left: Mapping[str, int]
    """What each balance named holds after the take."""


@dataclass(frozen=True)
class Short:
    left: Mapping[str, int]
    """What each balance named holds: nothing was taken."""
    retry_after: int | None
    """Seconds until every balance would have enough; None when one never will by itself."""


@dataclass(frozen=True)
class Given:
    left: Mapping[str, int]


@dataclass(frozen=True)
class Charged:
    left: Mapping[str, int]


@dataclass(frozen=True)
class BalancesRead:
    balances: tuple[Balance, ...]
    """As of now, in the order named."""


@dataclass(frozen=True)
class BalancesListed:
    balances: tuple[Balance, ...]
    """As of now, in name order."""
    next: str | None
    """The name to list after for the next page; None on the last one."""


@dataclass(frozen=True)
class Deleted:
    pass


@dataclass(frozen=True)
class Missing:
    names: tuple[str, ...]
    """The names with no balance."""


@dataclass(frozen=True)
class Rejected:
    reason: str


@dataclass(frozen=True)
class Full:
    reason: str
    """The app holds as many balances as it may."""


@dataclass(frozen=True)
class Unreachable:
    pass


CreateBalancesResult = Created | Rejected | Full | Unreachable
TakeCreditsResult = Taken | Short | Missing | Rejected | Unreachable
GiveCreditsResult = Given | Missing | Rejected | Unreachable
ChargeCreditsResult = Charged | Missing | Rejected | Unreachable
ReadBalancesResult = BalancesRead | Missing | Rejected | Unreachable
ListBalancesResult = BalancesListed | Rejected | Unreachable
DeleteBalancesResult = Deleted | Rejected | Unreachable
