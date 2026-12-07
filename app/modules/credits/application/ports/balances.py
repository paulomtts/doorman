from collections.abc import Mapping
from typing import Literal, Protocol

from app.kernel.refill import Refill
from app.modules.credits.domain.published import Answer, Balance


class Balances(Protocol):
    """An app's balances, each refilled from its stored amount and time whenever it is touched. `now` is epoch
    microseconds."""

    def create(self, app: str, names: tuple[str, ...], capacity: int, refill: Refill, start: int | None, now: int) -> None:
        """Makes each name that is new, full or at `start`, refilled from `now`; gives each that exists the new settings
        as `resettled` says, keeping its amount and ignoring `start`. Raises TooManyBalances, changing nothing, when the
        new ones would take the app past `MOST_BALANCES`."""
        ...

    def move(self, app: str, kind: Literal["take", "give", "charge"], amounts: Mapping[str, int], key: str | None, now: int) -> Answer:
        """Takes, gives or charges (`kind` is "take", "give" or "charge") each amount in one step. A take is all or
        nothing; a give stops at capacity; a charge may go below zero. A key the app used within a day returns the
        answer of that move and changes nothing; only a move that went through is remembered. Raises BalanceMissing for
        names with no balance, and OverCapacity for a take of more than a capacity, changing nothing."""
        ...

    def read(self, app: str, names: tuple[str, ...], now: int) -> tuple[Balance, ...]:
        """The balances as of `now`, in the order named. Raises BalanceMissing for names with no balance."""
        ...

    def page(self, app: str, prefix: str, after: str | None, now: int) -> tuple[Balance, ...]:
        """Up to `MOST_A_PAGE + 1` of the app's balances whose names start with `prefix` and come after `after`, in
        name order, as of `now`."""
        ...

    def delete(self, app: str, names: tuple[str, ...]) -> None:
        """Removes the balances named; a name with none is passed over."""
        ...
