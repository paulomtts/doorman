from collections.abc import Mapping
from dataclasses import dataclass

from app.kernel.refill import Refill

MOST_ENTRIES, MOST_BALANCES, MOST_A_PAGE = 100, 1_000_000, 100
"""Balances named in one call; balances one app may hold; balances listed a page."""


@dataclass(frozen=True)
class Balance:
    """One of an app's balances as of the moment it is read."""

    name: str
    amount: int
    """Below zero only through a charge."""
    capacity: int
    refill: Refill


@dataclass(frozen=True)
class NewBalances:
    """Balances to make, all with the same settings, or to set again when they exist."""

    names: tuple[str, ...]
    capacity: int
    refill: Refill = Refill()
    """How they refill; never, unless it says otherwise."""
    start: int | None = None
    """What a new balance begins with; full when None. A balance that exists keeps its amount."""


@dataclass(frozen=True)
class Answer:
    """What a take, give or charge did: whether it went through, and what each balance named holds after it."""

    ok: bool
    left: Mapping[str, int]
    retry_after: int | None = None
    """For a take refused as short, the seconds until it would be enough; None when it never will by itself."""
