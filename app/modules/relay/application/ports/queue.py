from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from app.modules.relay.domain.delivery import Record, Waiting
from app.modules.relay.domain.values import DeliveryId


@dataclass(frozen=True)
class Accepted:
    """What a send queued: a delivery ID for each receiver, and the credits taken from each balance spent from."""

    ids: Mapping[str, DeliveryId]
    charged: Mapping[str, int]


class Queue(Protocol):
    """Every delivery and its status. Times are epoch seconds."""

    def accept(self, jobs: tuple[Waiting, ...], key: str | None, spend: Mapping[str, int], now: int) -> Accepted:
        """Queues the jobs, all of one sender, `pending` with no attempt, and takes `spend` from the sender's balances,
        in one transaction. A `(sender, key)` seen in the last 24 hours returns that send's answer and changes nothing;
        only a send that queued something is remembered. Raises QueueFull, changing nothing, when a receiver already has
        `MOST_WAITING` pending, or `MOST_FROM_ONE` from this sender; CreditsShort when a balance spent from is short."""
        ...

    def get(self, sender: str, ids: tuple[str, ...]) -> tuple[Record, ...]:
        """The deliveries of these IDs that `sender` sent; any other ID is passed over."""
        ...

    def page(self, sender: str, status: str | None, publication: str | None, after: str | None) -> tuple[Record, ...]:
        """Up to `MOST_A_PAGE + 1` of what `sender` sent, in ID order after `after`, of `status` and `publication` when
        they are given."""
        ...

    def cancel(self, sender: str, ids: tuple[str, ...], now: int) -> tuple[Record, ...]:
        """Makes each of these IDs that `sender` sent and that is `pending` `cancelled`, and returns those it changed."""
        ...
