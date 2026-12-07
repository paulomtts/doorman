from collections.abc import Mapping
from dataclasses import dataclass

from app.modules.credits.domain.published import NewBalances


@dataclass(frozen=True)
class CreateBalances:
    app: str
    """The calling app, as its token names it; every command acts on its own balances only."""
    balances: NewBalances


@dataclass(frozen=True)
class TakeCredits:
    app: str
    amounts: Mapping[str, int]
    """Credits to take, by balance: every one has enough, or none is touched."""
    key: str | None = None
    """The same key again within a day returns the first answer and takes nothing more."""


@dataclass(frozen=True)
class GiveCredits:
    app: str
    amounts: Mapping[str, int]
    """Credits to put back, by balance; none rises above its capacity."""
    key: str | None = None


@dataclass(frozen=True)
class ChargeCredits:
    app: str
    amounts: Mapping[str, int]
    """Credits to subtract, by balance, whatever each holds: a balance may go below zero."""
    key: str | None = None


@dataclass(frozen=True)
class ReadBalances:
    app: str
    names: tuple[str, ...]


@dataclass(frozen=True)
class ListBalances:
    app: str
    prefix: str = ""
    after: str | None = None
    """The last name of the page before, to list the next one."""


@dataclass(frozen=True)
class DeleteBalances:
    app: str
    names: tuple[str, ...]
