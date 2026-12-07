from app.kernel.errors import DomainError
from app.modules.credits.domain.published import MOST_BALANCES


class BalanceInvalid(DomainError):
    reason = "The request about balances is not valid."


class BalanceMissing(DomainError):
    """Names the app has no balance under: a misspelled name must not pass for an empty balance."""

    reason = "No balance has that name."

    def __init__(self, names: tuple[str, ...]):
        super().__init__(f"No balance is named: {', '.join(names)}.")
        self.names = names


class OverCapacity(DomainError):
    """A take of more than a balance can ever hold, which no wait would satisfy."""

    reason = "A take is more than the capacity of a balance."

    def __init__(self, names: tuple[str, ...]):
        super().__init__(f"A take is more than the capacity of: {', '.join(names)}.")
        self.names = names


class TooManyBalances(DomainError):
    reason = f"An app may hold {MOST_BALANCES:,} balances at most."
