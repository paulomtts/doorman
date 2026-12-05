from collections.abc import Mapping, Sequence
from typing import Literal

from app.kernel.logic.refill import MICRO
from app.kernel.refill import Refill
from app.kernel.time import Clock
from app.modules.credits.application.ports.balances import Balances
from app.modules.credits.domain.published import MOST_A_PAGE, Answer, Balance
from app.modules.credits.domain.rules import BalanceRules


class BalanceService:
    """An app's own balances: made, moved, read, listed and removed, each call checked before any is touched."""

    def __init__(self, balances: Balances, clock: Clock):
        self._balances, self._clock = balances, clock

    def create(self, app: str, names: Sequence[str], capacity: int, refill: Refill, start: int | None) -> None:
        BalanceRules.check_names(names)
        BalanceRules.check_settings(capacity, refill, start)
        self._balances.create(app, tuple(names), capacity, refill, start, self._now())

    def move(self, app: str, kind: Literal["take", "give", "charge"], amounts: Mapping[str, int], key: str | None) -> Answer:
        """`kind` is "take", "give" or "charge"."""
        BalanceRules.check_amounts(amounts)
        BalanceRules.check_key(key)
        return self._balances.move(app, kind, dict(amounts), key, self._now())

    def read(self, app: str, names: Sequence[str]) -> tuple[Balance, ...]:
        BalanceRules.check_names(names)
        return self._balances.read(app, tuple(names), self._now())

    def list(self, app: str, prefix: str, after: str | None) -> tuple[tuple[Balance, ...], str | None]:
        """A page of `MOST_A_PAGE` balances, and the name to list after for the next one; None on the last page."""
        BalanceRules.check_page(prefix, after)
        found = self._balances.page(app, prefix, after, self._now())
        page = found[:MOST_A_PAGE]
        return page, page[-1].name if len(found) > MOST_A_PAGE else None

    def delete(self, app: str, names: Sequence[str]) -> None:
        BalanceRules.check_names(names)
        self._balances.delete(app, tuple(names))

    def _now(self) -> int:
        """Epoch microseconds, from one reading of the clock."""
        now = self._clock.now()
        return int(now.timestamp()) * MICRO + now.microsecond
