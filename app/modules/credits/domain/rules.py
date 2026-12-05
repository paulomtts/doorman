import unicodedata
from collections.abc import Mapping, Sequence

from app.kernel.refill import DAILY, MONTHLY, NEVER, STEADY, WEEKLY, Refill
from app.modules.credits.domain.errors import BalanceInvalid
from app.modules.credits.domain.published import MOST_ENTRIES

LONGEST_NAME, LONGEST_KEY = 200, 100
MOST_CREDITS = 10**12
"""The largest capacity, amount moved or steady refill amount."""
LONGEST_PERIOD = 365 * 24 * 60 * 60
"""A steady refill's period, in seconds: a year at most."""
MODES = (NEVER, STEADY, DAILY, WEEKLY, MONTHLY)


class BalanceRules:
    """The bounds of what an app may ask of its balances, checked before any is touched."""

    @staticmethod
    def check_names(names: Sequence[str]) -> None:
        """1 to `MOST_ENTRIES` names, each 1 to `LONGEST_NAME` characters with no control or surrogate characters."""
        if isinstance(names, str) or not 1 <= len(names) <= MOST_ENTRIES:
            raise BalanceInvalid(f"Name 1 to {MOST_ENTRIES} balances at a time.")
        if not all(isinstance(name, str) and 1 <= len(name) <= LONGEST_NAME and not BalanceRules._controls(name) for name in names):
            raise BalanceInvalid(f"A balance's name is 1 to {LONGEST_NAME} characters, with no control or surrogate characters.")

    @staticmethod
    def check_settings(capacity: int, refill: Refill, start: int | None) -> None:
        """A capacity of 1 to `MOST_CREDITS`; a refill of a known mode, where only `steady` has an amount (1 to
        `MOST_CREDITS`) and a period (1 second to a year); a start, if any, from 0 to the capacity."""
        if not BalanceRules._whole(capacity, 1, MOST_CREDITS):
            raise BalanceInvalid(f"The capacity must be a whole number from 1 to {MOST_CREDITS}.")
        if not isinstance(refill, Refill) or refill.mode not in MODES:
            raise BalanceInvalid("The refill is never, steady, daily, weekly or monthly.")
        if refill.mode == STEADY:
            if not (BalanceRules._whole(refill.amount, 1, MOST_CREDITS) and BalanceRules._whole(refill.per, 1, LONGEST_PERIOD)):
                raise BalanceInvalid(f"A steady refill adds 1 to {MOST_CREDITS} credits every 1 to {LONGEST_PERIOD} seconds.")
        elif refill.amount != 0 or refill.per != 0:
            raise BalanceInvalid("Only a steady refill has an amount and a period.")
        if start is not None and not BalanceRules._whole(start, 0, capacity):
            raise BalanceInvalid("The start must be a whole number from 0 to the capacity.")

    @staticmethod
    def check_amounts(amounts: Mapping[str, int]) -> None:
        """1 to `MOST_ENTRIES` balances by name, each moved by a whole number of credits from 1 to `MOST_CREDITS`."""
        BalanceRules.check_names(tuple(amounts))
        if not all(BalanceRules._whole(amount, 1, MOST_CREDITS) for amount in amounts.values()):
            raise BalanceInvalid(f"Each amount must be a whole number from 1 to {MOST_CREDITS}.")

    @staticmethod
    def check_key(key: str | None) -> None:
        """No key, or one of 1 to `LONGEST_KEY` characters with no control or surrogate characters, which the database would
        refuse."""
        if key is not None and not (isinstance(key, str) and 1 <= len(key) <= LONGEST_KEY and not BalanceRules._controls(key)):
            raise BalanceInvalid(f"A key is 1 to {LONGEST_KEY} characters, with no control or surrogate characters.")

    @staticmethod
    def check_page(prefix: str, after: str | None) -> None:
        """A prefix of up to `LONGEST_NAME` characters with no control or surrogate characters, and `after`, if any, a name."""
        if not isinstance(prefix, str) or len(prefix) > LONGEST_NAME or BalanceRules._controls(prefix):
            raise BalanceInvalid(f"A prefix is up to {LONGEST_NAME} characters, with no control or surrogate characters.")
        if after is not None:
            BalanceRules.check_names((after,))

    @staticmethod
    def _whole(value: int, least: int, most: int) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and least <= value <= most

    @staticmethod
    def _controls(text: str) -> bool:
        """A control character, or a lone surrogate, which no UTF-8 text can hold and the database would refuse."""
        return any(unicodedata.category(character) in ("Cc", "Cs") for character in text)
