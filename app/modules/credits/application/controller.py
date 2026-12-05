from collections.abc import Callable
from typing import Literal

from app.kernel.errors import Unavailable
from app.modules.credits.application.services.balance_service import BalanceService
from app.modules.credits.contract import (
    BalancesListed,
    BalancesRead,
    ChargeCredits,
    ChargeCreditsResult,
    Charged,
    CreateBalances,
    CreateBalancesResult,
    Created,
    DeleteBalances,
    DeleteBalancesResult,
    Deleted,
    Full,
    GiveCredits,
    GiveCreditsResult,
    Given,
    ListBalances,
    ListBalancesResult,
    Missing,
    ReadBalances,
    ReadBalancesResult,
    Rejected,
    Short,
    TakeCredits,
    TakeCreditsResult,
    Taken,
    Unreachable,
)
from app.modules.credits.domain.errors import BalanceInvalid, BalanceMissing, OverCapacity, TooManyBalances
from app.modules.credits.domain.published import Answer


class CreditsController:
    def __init__(self, balances: BalanceService):
        self._balances = balances

    def create(self, command: CreateBalances) -> CreateBalancesResult:
        try:
            self._balances.create(command.app, command.names, command.capacity, command.refill, command.start)
        except BalanceInvalid as error:
            return Rejected(error.reason)
        except TooManyBalances as error:
            return Full(error.reason)
        except Unavailable:
            return Unreachable()
        return Created()

    def take(self, command: TakeCredits) -> TakeCreditsResult:
        return self._move("take", command, lambda answer: Taken(answer.left) if answer.ok else Short(answer.left, answer.retry_after))

    def give(self, command: GiveCredits) -> GiveCreditsResult:
        return self._move("give", command, lambda answer: Given(answer.left))

    def charge(self, command: ChargeCredits) -> ChargeCreditsResult:
        return self._move("charge", command, lambda answer: Charged(answer.left))

    def read(self, command: ReadBalances) -> ReadBalancesResult:
        try:
            balances = self._balances.read(command.app, command.names)
        except BalanceInvalid as error:
            return Rejected(error.reason)
        except BalanceMissing as error:
            return Missing(error.names)
        except Unavailable:
            return Unreachable()
        return BalancesRead(balances)

    def list(self, command: ListBalances) -> ListBalancesResult:
        try:
            balances, following = self._balances.list(command.app, command.prefix, command.after)
        except BalanceInvalid as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return BalancesListed(balances, following)

    def delete(self, command: DeleteBalances) -> DeleteBalancesResult:
        try:
            self._balances.delete(command.app, command.names)
        except BalanceInvalid as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Deleted()

    def _move[R](
        self, kind: Literal["take", "give", "charge"], command: TakeCredits | GiveCredits | ChargeCredits, done: Callable[[Answer], R]
    ) -> R | Missing | Rejected | Unreachable:
        """A take, give or charge, with the failures every one of them shares; `done` says what went through."""
        try:
            answer = self._balances.move(command.app, kind, command.amounts, command.key)
        except (BalanceInvalid, OverCapacity) as error:
            return Rejected(error.reason)
        except BalanceMissing as error:
            return Missing(error.names)
        except Unavailable:
            return Unreachable()
        return done(answer)
