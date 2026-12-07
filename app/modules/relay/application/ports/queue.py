from collections.abc import Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from app.modules.relay.domain.delivery import Record, Skip, Waiting
from app.modules.relay.domain.values import DeliveryId, PublicationId


@dataclass(frozen=True)
class Accepted:
    """What a send queued: a delivery ID for each receiver, and the credits taken from each balance spent from."""

    ids: Mapping[str, DeliveryId]
    charged: Mapping[str, int]


@dataclass(frozen=True)
class Publication:
    """What a publish made: its ID, the copies queued, the subscribers left out because their queue was full, and the
    credits taken from each balance spent from. The names `made` and `full` are held by the `no-twins` check: named
    `copies` and `skipped` it would be reported as the contract's `Published` written twice, so do not rename them."""

    id: PublicationId
    made: int
    """The copies queued."""
    full: tuple[str, ...]
    """The subscribers left out because their queue was full, by name. The publish's answer gives only how many;
    the publisher's log line for each skip names it."""
    charged: Mapping[str, int]


@dataclass(frozen=True)
class Lines:
    """Lines the API kept for a dispatcher to write, as `Queue.lines` hands them out."""

    cancelled: tuple[Record, ...]
    """The deliveries a sender's cancel stopped, as they are now."""
    skips: tuple[Skip, ...]
    """The subscribers each publish left out because their queue was full."""


class Claiming(Protocol):
    """One receiver's deliveries, while this dispatcher alone claims for it: every call is in one transaction that
    holds the receiver's claim lock, committed when the claim ends. What each job the claim made `failed` or
    `cancelled` spent is given back in that transaction, by `paced` or else as the claim ends."""

    def put_back(self) -> tuple[Record, ...]:
        """Makes each of the receiver's `delivering` rows whose lease has run out `pending` again, due at once, its
        attempts as they are (the lost attempt counts), or `failed` when that was attempt `MOST_ATTEMPTS`; returns those
        it made `failed`. Each change is conditional on the row still being `delivering` on that lease; a row another
        transaction holds is passed over, not waited for, and put back by a later claim."""
        ...

    def in_flight(self) -> int:
        """The receiver's `delivering` rows."""
        ...

    def candidates(self, limit: int, passed: tuple[str, ...] = ()) -> tuple[Waiting, ...]:
        """Up to `limit` of the receiver's `pending` rows whose retry time has passed and whose `expires_at` has not,
        but those named in `passed`, oldest first, locked (skipping rows another transaction holds) until the claim
        ends. A claim may call it again, passing over the rows it has already chosen."""
        ...

    def cancel(self, ids: tuple[str, ...]) -> tuple[Record, ...]:
        """Makes each of these rows that is still `pending` `cancelled`; returns those it changed."""
        ...

    def paces(self, balances: tuple[str, ...]) -> Mapping[str, tuple[int, int | None]]:
        """For each of the receiver's balances of these names that exists, the whole credits it holds now (none below
        0) and the seconds until it would hold 1 again once those are spent, None when it never would by itself. Locks
        nothing."""
        ...

    def wait_routes(self, jobs: tuple[str, ...], events: tuple[tuple[str, str], ...], until: int, passed: tuple[str, ...] = ()) -> None:
        """In one statement, leaves every one of the receiver's `pending` rows that is due now, a job named in `jobs`
        (from any sender) or a copy of an event in `events` (as `(publisher, event)`), and not named in `passed`,
        `pending`, its attempts as they are, but due at `until`: the routes a short pace paces wait whole, so they never
        hold back the receiver's other deliveries and their own rows stay in the order sent. Locks the rows it changes
        in ID order, passing over any another transaction holds; call it before `paced`, which locks the balances
        last."""
        ...

    def rest(self, until: int) -> None:
        """Leaves every one of the receiver's `pending` rows that is due now `pending`, its attempts as they are, but
        due at `until`, as `wait_routes` does for some routes: the receiver leaves the receivers `due` lists until
        then."""
        ...

    def paced(self, balances: tuple[str, ...]) -> tuple[int | None, ...]:
        """For each name in turn, one for each delivery about to be taken whose endpoint is paced, takes 1 from the
        receiver's balance of that name: 0 when it was taken or the receiver holds no such balance, else the seconds
        until it would hold 1, None when it never would by itself. What the claim made `failed` or `cancelled` so far is
        given back in the same step, so that every balance the claim changes is locked once, by app and then by name,
        after its delivery rows: call it at most once, after `put_back`, `cancel` and `wait_routes`."""
        ...

    def wait(self, id: str, until: int) -> None:
        """Leaves one of the candidates `pending`, its attempts as they are, but due at `until`."""
        ...

    def take(self, ids: tuple[str, ...], now: int) -> Mapping[str, int]:
        """Makes each of these rows that is still `pending` and whose `expires_at` is after `now` `delivering`, adds
        one to its attempts and sets its lease to `now` + `LEASE`; returns the attempt number of each taken, by ID.
        `now` is the time the claim began."""
        ...


class Queue(Protocol):
    """Every delivery and its status. Times are epoch seconds. A payload is kept only while its delivery is `pending`
    or `delivering`: whatever makes a delivery `delivered`, `failed`, `expired` or `cancelled` removes its payload in
    the same change, and nothing reads one after that; the record stays until `forget` removes it."""

    def answered(self, sender: str, key: str, now: int) -> Accepted | None:
        """The answer a send by `sender` under `key` was given in the 24 hours before `now`; None when there is none."""
        ...

    def accept(self, jobs: tuple[Waiting, ...], key: str | None, spend: Mapping[str, int], now: int) -> Accepted:
        """Queues the jobs, all of one sender, `pending` with no attempt, and takes `spend` from the sender's balances,
        in one transaction. A `(sender, key)` seen in the last 24 hours returns that send's answer and changes nothing;
        only a send that queued something is remembered. Raises QueueFull, changing nothing, when a receiver already has
        `MOST_WAITING` pending, or `MOST_FROM_ONE` from this sender. `spend` is taken once for each job, all or nothing,
        from those of the sender's balances that exist (a name with none is passed over, and not in `charged`); raises
        CreditsShort, changing nothing, when one holds less, with the seconds until all would hold enough, None when
        one never will by itself or is asked more than its capacity. Each job keeps what it spent, given back once, in
        the same transaction, by whatever makes it `failed`, `expired` or `cancelled`, never above a capacity, and
        dropped for a balance deleted since."""
        ...

    def published(self, publisher: str, key: str, now: int) -> Publication | None:
        """The answer a publish by `publisher` under `key` was given in the 24 hours before `now`; None when there is
        none."""
        ...

    def publish(
        self,
        publication: PublicationId,
        publisher: str,
        event: str,
        copies: tuple[Waiting, ...],
        key: str | None,
        spend: Mapping[str, int],
        now: int,
    ) -> Publication:
        """Writes the publication and queues its copies, each of kind `event` from `publisher` to one subscriber,
        `pending` with no attempt and no key, in one transaction. It counts what waits for each subscriber and leaves
        out every copy whose receiver already has `MOST_WAITING` pending, or `MOST_FROM_ONE` from this publisher:
        `full` names those subscribers, `made` counts the rows written; a publish is never refused for a full queue.
        `spend` is taken once from the publisher's balances, as `accept` takes it, when at least one copy is written;
        with none, nothing is taken, a short balance refuses nothing, and `charged` is empty. What it took is given
        back by `refund_publications` once every copy is `failed`, `expired` or `cancelled`, and never when one was
        delivered. A `(publisher, key)` seen in the last 24 hours returns that publish's answer, its skips included,
        and changes nothing: an answer whose ID is not `publication` is such a one. Takes the same `queue:` locks as
        `accept`, so the caps are exact. A publish that leaves a subscriber out keeps, in the same transaction, one
        line for `lines` to hand out; one that answers an earlier publish's key keeps none."""
        ...

    def get(self, sender: str, ids: tuple[str, ...]) -> tuple[Record, ...]:
        """The deliveries of these IDs that `sender` sent; any other ID is passed over."""
        ...

    def page(self, sender: str, status: str | None, publication: str | None, after: str | None) -> tuple[Record, ...]:
        """Up to `MOST_A_PAGE + 1` of what `sender` sent, in ID order after `after`, of `status` and `publication` when
        they are given."""
        ...

    def cancel(self, sender: str, ids: tuple[str, ...], now: int) -> tuple[Record, ...]:
        """Makes each of these IDs that `sender` sent and that is `pending` `cancelled`, and returns those it changed.
        In the same transaction it keeps one line for each it changed, for `lines` to hand out: the cancel writes to no
        log server."""
        ...

    def lines(self, most: int) -> Lines:
        """Takes up to `most` of the lines kept by `cancel` and `publish`, oldest first, and removes them, in one
        transaction committed before it returns: each line is handed out once, to one caller (a line another
        transaction holds is passed over, not waited for), and one handed out is not kept, whatever becomes of it. A
        line whose delivery or publication is gone is dropped. No payload is kept with a line. At most about
        `MOST_LINES_KEPT` are kept: the request that keeps one more removes the oldest unwritten, so they do not pile
        up while no dispatcher takes them."""
        ...

    def due(self, now: int, limit: int) -> tuple[str, ...]:
        """Up to `limit` receivers, each once, that have either a `delivering` row whose lease has run out
        (`lease_until <= now`), whatever the receiver's state, disabled or gone included; or a `pending` row whose retry
        time has passed (`due_at <= now`) and whose `expires_at` has not (`expires_at > now`), while the receiver is
        not disabled and has fewer than `MOST_IN_FLIGHT` `delivering` rows on a live lease. Those with the fewest
        `delivering` rows on a live lease come first, so a receiver whose attempts hang cannot take every free thread
        from the others; among them, oldest first by their oldest such row. A receiver with no app row is not
        disabled: its jobs are listed, to be cancelled."""
        ...

    def claiming(self, receiver: str, now: int) -> AbstractContextManager[Claiming | None]:
        """One transaction holding `claim:<receiver>`, taken without waiting; None, and nothing done, when another
        dispatcher holds it. The transaction commits when the block ends, and rolls back if it raises; a commit that
        fails raises `Unavailable` on leaving the block, and then nothing in it happened."""
        ...

    def finish(self, id: str, attempts: int, status: str, http_status: int | None, due_at: int | None, now: int) -> Record | None:
        """Writes an attempt's result, in one statement, only if the row is still `delivering` on attempt `attempts`:
        its status, the answer's status, the retry time (None for a final status), and no lease. None, changing
        nothing, when the row moved on: its lease ran out and it was put back, taken again or failed. A job made
        `failed` gives back what it spent, in the same transaction; a row already final gives back nothing. Tried
        again a few times over about two seconds while the database does not answer, then `Unavailable`."""
        ...

    def release(self, id: str, attempts: int, now: int) -> Record | None:
        """Puts back an attempt that was not made, in one statement, only if the row is still `delivering` on attempt
        `attempts`: `pending`, due at `now`, no lease, and its attempts one fewer, so the attempt is not counted and the
        next one carries the same number. Its payload stays and nothing is given back. None, changing nothing, when the
        row moved on. Tried once and never again, whatever the database answers: the holder of an attempt writes at
        most one release, so a row taken again under the same number is never put back by its earlier holder. When it
        raises `Unavailable` the release may or may not have been written; if not, the lease runs out and the attempt
        counts."""
        ...

    def sweeping(self) -> AbstractContextManager[bool]:
        """Tries the `sweep` lock without waiting; whether this process holds it for the block. The lock is held on a
        connection of its own and opens no transaction: each step of the sweep commits on its own."""
        ...

    def expire(self, now: int) -> tuple[Record, ...]:
        """Makes `pending` rows whose `expires_at` has come `expired`, a bounded step of them (about a thousand),
        lowest ID first; returns those it changed, none once there are none left. A `delivering` row is never expired.
        In a transaction of its own, committed before it returns: call it again until it returns none."""
        ...

    def routes(self) -> tuple[tuple[str, str, str, str], ...]:
        """Each `(kind, sender, receiver, name)` that has a `pending` row, once."""
        ...

    def cancel_route(self, kind: str, sender: str, receiver: str, name: str, now: int) -> tuple[Record, ...]:
        """Makes `pending` rows of this route `cancelled`, a bounded step of them as `expire` does; returns those it
        changed, none once there are none left. In a transaction of its own, committed before it returns: call it again
        until it returns none."""
        ...

    def refund_publications(self, now: int) -> int:
        """Gives back to its publisher's balances what each publication spent, once, when every one of its copies is
        `failed`, `expired` or `cancelled`, and returns how many it gave back. A copy is never given back on its own,
        and a publication none of whose copies is left is never given back. A paid publication one of whose copies was
        delivered is never given back either: it is marked so once, and not weighed again. Each of these steps is a
        transaction of its own; run before `forget`, which removes no copy of a publication until all of them are
        final, so none is removed before its publication was weighed."""
        ...

    def forget(self, now: int) -> None:
        """Removes the payload of each final delivery that still has one (none does that this version made final),
        each delivery final for 30 days (an event's copies only once every copy of its publication is), each
        publication 30 days old none of whose copies is left, and each key older than a day. Each of these steps is a
        transaction of its own, so a failure may leave the later ones undone (a publication may outlive its copies
        until the next run); it may be run again at any time."""
        ...
