"""`doorman.credits`: named balances of credits an app keeps in doorman, taken, given back and charged in one step."""

import builtins
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import overload

from doorman_client.errors import DoormanError
from doorman_client.paths import listed, several, within
from doorman_client.transport import AppCalls, json_of

MINUTE, HOUR, DAY, WEEK = 60, 3600, 86400, 604800
"""Seconds, for a steady refill's period: `Steady(100, per=HOUR)`."""
DAILY, WEEKLY, MONTHLY = "daily", "weekly", "monthly"
"""When a `Reset` fills a balance back to its capacity: at 00:00 UTC of each day, of each Monday, or of each month's 1st."""


@dataclass(frozen=True)
class Never:
    """A balance that never refills by itself: only `give` adds to it."""


@dataclass(frozen=True)
class Steady:
    """`amount` credits added every `per` seconds, never above the capacity: `Steady(100, per=HOUR)`."""

    amount: int
    per: int


@dataclass(frozen=True)
class Reset:
    """Filled back to its capacity at 00:00 UTC `every` day (`DAILY`), Monday (`WEEKLY`) or month's 1st (`MONTHLY`)."""

    every: str

    def __post_init__(self) -> None:
        if self.every not in (DAILY, WEEKLY, MONTHLY):
            raise ValueError("A reset is daily, weekly or monthly: Reset(DAILY), Reset(WEEKLY) or Reset(MONTHLY).")


@dataclass(frozen=True)
class Balance:
    """One balance as of the moment it was read."""

    name: str
    amount: int
    """Below zero only after a `charge`."""
    capacity: int
    refill: Never | Steady | Reset


@dataclass(frozen=True)
class Take:
    """What a take did. `ok` is whether every amount was taken; when it is false, nothing was. `left` is what the
    balance holds after it, or with a list or a mapping, `{name: amount}` for each. `retry_after` is, for a take that
    was short, the seconds until it would be enough, `None` when it never will by itself."""

    ok: bool
    left: int | dict[str, int]
    retry_after: int | None


class Credits:
    """An app's balances of credits, each known by a name of 1 to 200 characters the app chooses (`"api"`,
    `"user:42"`), and seen by no other app. One call takes one name, a list of up to 100 names, or for `take`, `give`
    and `charge` a mapping of up to 100 names to amounts; with several, doorman does all or none.

    `key`, on `take`, `give` and `charge`, makes the call safe to send again: once a call with a key has gone
    through, any call with that key in the next day moves nothing and gets the first one's answer. A take that was
    short is not kept, so its key can be sent again. Keys are the app's own, one set for all three calls.

    Example:
        ```python
        await doorman.credits.create(f"user:{user.user_id}", capacity=100, refill=Steady(100, per=HOUR))
        taken = await doorman.credits.take(f"user:{user.user_id}", 5, key=request_id)
        if not taken.ok:
            raise TooBusy(retry_after=taken.retry_after)
        ```

    A name doorman does not hold raises `DoormanError` with status 404. doorman allows each app 6,000 names a minute,
    each name of a call counting once, and a listing counting once.
    """

    def __init__(self, calls: AppCalls):
        self._calls = calls

    async def create(
        self, name: str | Iterable[str], *, capacity: int, refill: Never | Steady | Reset = Never(), start: int | None = None
    ) -> None:
        """Makes each balance named, holding `capacity` unless `start` says less. A balance that exists takes these
        settings and keeps its amount, lowered to the capacity if it held more, so creating at start-up every time is
        safe.

        Example:
            ```python
            await doorman.credits.create(["api", "exports"], capacity=1000, refill=Reset(DAILY))
            ```
        """
        if not isinstance(refill, Never | Steady | Reset):
            raise ValueError("A refill is Never(), Steady(amount, per=seconds) or Reset(DAILY, WEEKLY or MONTHLY).")
        body: dict[str, object] = {"names": list(_names(name)), "capacity": capacity, "refill": _sent(refill)}
        if start is not None:
            body["start"] = start
        await self._calls.call("PUT", "/credits", json=body)

    async def take(self, name: str | Iterable[str] | Mapping[str, int], amount: int = 1, *, key: str | None = None) -> Take:
        """Takes `amount` from the balance, or from each balance of a list, or each amount of a mapping from its
        balance: all of them, or none when one holds too little. Too little is an answer, not an error.

        Example:
            ```python
            taken = await doorman.credits.take("api")
            taken = await doorman.credits.take({"api": 1, "exports": 10}, key=request_id)
            ```
        """
        amounts = _amounts(name, amount)
        answer = json_of(await self._calls.call("POST", "/credits/take", json=_moved(amounts, key)))
        return Take(answer.get("ok") is True, _left(name, amounts, answer), answer.get("retry_after"))

    async def give(self, name: str | Iterable[str] | Mapping[str, int], amount: int | None = None, *, key: str | None = None) -> None:
        """Gives `amount` back to the balance, or to each balance of a list, or each amount of a mapping to its
        balance, none above its capacity: for work taken for that did not happen."""
        await self._calls.call("POST", "/credits/give", json=_moved(_amounts(name, _needed(name, amount)), key))

    async def charge(self, name: str | Iterable[str] | Mapping[str, int], amount: int | None = None, *, key: str | None = None) -> None:
        """Takes `amount` from the balance, or from each balance of a list, or each amount of a mapping from its
        balance, whatever it holds: a balance may go below zero, and takes no more until refills bring it back. For
        what is known only after the work, such as its cost in tokens."""
        await self._calls.call("POST", "/credits/charge", json=_moved(_amounts(name, _needed(name, amount)), key))

    @overload
    async def read(self, name: str) -> Balance: ...
    @overload
    async def read(self, name: Iterable[str]) -> builtins.list[Balance]: ...

    async def read(self, name: str | Iterable[str]) -> Balance | builtins.list[Balance]:
        """The balance named as of now, or with a list, each in the order named. A name doorman does not hold raises
        `DoormanError` with status 404."""
        names = _names(name)
        rows = json_of(await self._calls.call("POST", "/credits/read", json={"names": list(names)})).get("balances")
        if not isinstance(rows, list) or [row.get("name") if isinstance(row, dict) else None for row in rows] != list(names):
            raise DoormanError(None, "doorman did not answer every balance named.")
        balances = [_balance(row) for row in rows]
        return balances if several(name) else balances[0]

    async def delete(self, name: str | Iterable[str]) -> None:
        """Removes the balance named, or each of a list; a name doorman does not hold is passed over."""
        await self._calls.call("POST", "/credits/delete", json={"names": list(_names(name))})

    async def list(self, *, prefix: str = "", after: str | None = None) -> builtins.list[Balance]:
        """One page of up to 100 of the app's balances as of now, in name order, those whose name begins with
        `prefix` (case counts). For the next page, give the last name of this one as `after`; a page shorter than
        100 is the last.

        Example:
            ```python
            page = await doorman.credits.list(prefix="user:")
            while page:
                ...
                page = await doorman.credits.list(prefix="user:", after=page[-1].name)
            ```
        """
        params = {"prefix": prefix} if prefix else {}
        if after is not None:
            params["after"] = after
        rows = json_of(await self._calls.call("GET", "/credits", params=params)).get("balances")
        if not isinstance(rows, list):
            raise DoormanError(None, "doorman did not answer with a page of balances.")
        return [_balance(row) for row in rows]


def _names(name: object) -> tuple[str, ...]:
    """One name, or the names of a list, each once in the order given, at most `MOST_CHANGES`."""
    names = tuple(dict.fromkeys(listed(name, "balance name"))) if several(name) else (name,)
    if not all(isinstance(each, str) for each in names):
        raise ValueError("Give each balance name as text.")
    within(len(names))
    return names


def _amounts(name: object, amount: int) -> dict[str, int]:
    """A mapping as given, or `amount` for the name or each name of a list."""
    if isinstance(name, Mapping):
        if not all(isinstance(each, str) for each in name):
            raise ValueError("Give each balance name as text.")
        within(len(name))
        return dict(name)
    return dict.fromkeys(_names(name), amount)


def _needed(name: object, amount: int | None) -> int:
    """`give` and `charge` move a given amount: in a mapping, or as `amount`, not both."""
    if isinstance(name, Mapping) != (amount is None):
        raise ValueError("Give the amount: as `amount` for a name or a list of names, or in a mapping of names to amounts.")
    return amount


def _moved(amounts: dict[str, int], key: str | None) -> dict[str, object]:
    return {"amounts": amounts} if key is None else {"amounts": amounts, "key": key}


def _left(name: object, amounts: dict[str, int], answer: dict) -> int | dict[str, int]:
    """What each balance holds after a take: one number for one name, `{name: amount}` for a list or a mapping."""
    left = answer.get("left")
    if not isinstance(left, dict) or any(not isinstance(left.get(each), int) for each in amounts):
        raise DoormanError(None, "doorman did not answer every balance named.")
    if several(name):
        return {each: left[each] for each in amounts}
    return left[name]


def _sent(refill: Never | Steady | Reset) -> dict[str, object]:
    """A refill as doorman takes it: only a steady one has an amount and a period."""
    if isinstance(refill, Steady):
        return {"mode": "steady", "amount": refill.amount, "per": refill.per}
    if isinstance(refill, Reset):
        return {"mode": refill.every}
    return {"mode": "never"}


def _balance(row: dict) -> Balance:
    """A balance as doorman shows it."""
    refill = row["refill"]
    match refill.get("mode"):
        case "never":
            kind = Never()
        case "steady":
            kind = Steady(refill["amount"], per=refill["per"])
        case "daily" | "weekly" | "monthly" as every:
            kind = Reset(every)
        case mode:
            raise DoormanError(None, f"doorman answered with a refill this SDK does not know: {mode!r}.")
    return Balance(row["name"], row["amount"], row["capacity"], kind)
