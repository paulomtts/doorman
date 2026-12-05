from contextlib import contextmanager
from dataclasses import dataclass, replace

from app.kernel.errors import Unavailable
from app.modules.relay.application.ports.queue import Accepted, Publication
from app.modules.relay.domain.delivery import (
    CANCELLED,
    DELIVERING,
    EXPIRED,
    FAILED,
    LEASE,
    MOST_A_PAGE,
    MOST_ATTEMPTS,
    MOST_FROM_ONE,
    MOST_IN_FLIGHT,
    MOST_SUBSCRIPTIONS,
    MOST_WAITING,
    PENDING,
    Record,
    Subscription,
    Waiting,
)
from app.modules.relay.domain.errors import QueueFull, TooManySubscriptions

DAY = 24 * 60 * 60


class FakePeers:
    """The apps the relay can see, by name; any other does not exist. Reading one named in `unreadable` raises
    `Unavailable`, as a database that fails would."""

    def __init__(self, peers=(), unreadable=()):
        self.peers, self.unreadable = {peer.name: peer for peer in peers}, set(unreadable)

    def get(self, name):
        if name in self.unreadable:
            raise Unavailable()
        return self.peers.get(name)


@dataclass(frozen=True)
class Queued:
    """A job as it sits in the queue: its status and attempts, when a retry is due (None: at once) and when the lease
    of the attempt in flight ends."""

    job: Waiting
    status: str = PENDING
    attempts: int = 0
    due_at: int | None = None
    lease: int | None = None


class FakeSubscriptions:
    """Subscriptions as `{(subscriber, publisher, event): endpoint}`, in the order made; at most `most` for one
    subscriber. `down=True` makes every call raise `Unavailable`."""

    def __init__(self, subscriptions=(), most=MOST_SUBSCRIPTIONS, down=False):
        self.held = {(held.subscriber, held.publisher, held.event): held.endpoint for held in subscriptions}
        self.most, self.down = most, down

    def put(self, subscriber, events, endpoint):
        self._answer()
        named = {(subscriber, publisher, event) for publisher, event in events}
        if len({key for key in self.held if key[0] == subscriber} | named) > self.most:
            raise TooManySubscriptions()
        for key in sorted(named):
            self.held[key] = endpoint

    def remove(self, subscriber, publisher, event):
        self._answer()
        self.held.pop((subscriber, publisher, event), None)

    def of(self, subscriber):
        self._answer()
        return self._where(lambda key: key[0] == subscriber)

    def to(self, publisher, event):
        self._answer()
        return self._where(lambda key: key[1:] == (publisher, event))

    def get(self, subscriber, publisher, event):
        self._answer()
        endpoint = self.held.get((subscriber, publisher, event))
        return None if endpoint is None else Subscription(publisher, event, subscriber, endpoint)

    def _where(self, matches):
        return tuple(Subscription(*key[1:], key[0], self.held[key]) for key in sorted(self.held) if matches(key))

    def _answer(self):
        if self.down:
            raise Unavailable()


class FakeQueue:
    """Deliveries as `{id: Record}`, oldest first, with each job's `Waiting` in `jobs`, its retry time in `due_at`, its
    lease in `leases`, and each answer by `(sender, key)` in `keys` (which may be given), with the time it was given;
    each publication's answer by `(publisher, key)` in `publications` alike. `most_from_one` and
    `most_waiting` are the caps; `short`, an error, is raised by every `accept`, and by a `publish` that makes a copy,
    as a balance that is short would;
    `down=True` makes every call raise `Unavailable`. `disabled` names the receivers `due` passes over; `claimed` the
    receivers another dispatcher is claiming for; `sweep_busy` that another process holds the sweep; `balances` the
    seconds to wait a pace gives, by balance (0: paid). `forgotten` lists each time `forget` ran. `failing` names calls
    that raise `Unavailable`: a method's name, `claim:<receiver>` for the start of one receiver's claim, or
    `commit:<receiver>` for its commit (the fake's changes are not undone)."""

    def __init__(
        self,
        records=(),
        down=False,
        short=None,
        most_from_one=MOST_FROM_ONE,
        most_waiting=MOST_WAITING,
        queued=(),
        disabled=(),
        claimed=(),
        sweep_busy=False,
        balances=None,
        failing=(),
        keys=None,
        publications=None,
    ):
        self.rows = {record.id: record for record in records}
        self.jobs, self.keys, self.due_at, self.leases = {}, dict(keys or {}), {}, {}
        self.publications = dict(publications or {})
        self.down, self.short, self.most_from_one, self.most_waiting = down, short, most_from_one, most_waiting
        self.disabled, self.claimed, self.sweep_busy = set(disabled), set(claimed), sweep_busy
        self.balances, self.forgotten, self.failing = dict(balances or {}), [], set(failing)
        for entry in queued:
            job = entry.job
            self.jobs[job.id] = job
            self.rows[job.id] = Record(job.id, job.kind, job.sender, job.receiver, job.name, entry.status, entry.attempts, None, None)
            self.due_at[job.id], self.leases[job.id] = entry.due_at, entry.lease

    def answered(self, sender, key, now):
        self._answer()
        accepted, at = self.keys.get((sender, key), (None, now - DAY))
        return accepted if now - at < DAY else None

    def accept(self, jobs, key, spend, now):
        self._answer()
        if key is not None and (accepted := self.answered(jobs[0].sender, key, now)) is not None:
            return accepted
        if any(self._full(job.sender, job.receiver) for job in jobs):
            raise QueueFull()
        if self.short is not None:
            raise self.short
        for job in jobs:
            self.jobs[job.id] = job
            self.rows[job.id] = Record(job.id, job.kind, job.sender, job.receiver, job.name, PENDING, 0, None, None)
        accepted = Accepted({job.receiver: job.id for job in jobs}, {})
        if key is not None:
            self.keys[jobs[0].sender, key] = (accepted, now)
        return accepted

    def published(self, publisher, key, now):
        self._answer()
        return self._published(publisher, key, now)

    def publish(self, publication, publisher, event, copies, key, spend, now):
        """Looks the key up again itself, as the database does inside the publish's transaction."""
        self._answer()
        if key is not None and (first := self._published(publisher, key, now)) is not None:
            return first
        made = [copy for copy in copies if not self._full(publisher, copy.receiver)]
        if made and self.short is not None:
            raise self.short
        for copy in made:
            self.jobs[copy.id] = copy
            self.rows[copy.id] = Record(copy.id, copy.kind, publisher, copy.receiver, event, PENDING, 0, None, publication)
        answer = Publication(publication, len(made), tuple(copy.receiver for copy in copies if copy not in made), {})
        if key is not None:
            self.publications[publisher, key] = (answer, now)
        return answer

    def get(self, sender, ids):
        self._answer()
        return tuple(self.rows[id] for id in dict.fromkeys(ids) if id in self.rows and self.rows[id].sender == sender)

    def page(self, sender, status, publication, after):
        self._answer()
        found = sorted(
            (
                row
                for row in self.rows.values()
                if row.sender == sender
                and (status is None or row.status == status)
                and (publication is None or row.publication == publication)
                and (after is None or row.id > after)
            ),
            key=lambda row: row.id,
        )
        return tuple(found[: MOST_A_PAGE + 1])

    def cancel(self, sender, ids, now):
        self._answer()
        changed = []
        for row in self.get(sender, ids):
            if row.status == PENDING:
                self.rows[row.id] = replace(row, status=CANCELLED)
                changed.append(self.rows[row.id])
        return tuple(changed)

    def due(self, now, limit):
        self._answer()
        found = [
            row.receiver for row in self.rows.values() if self._lost(row, now) or (self._due(row, now) and self._open(row.receiver, now))
        ]
        return tuple(dict.fromkeys(found))[:limit]

    @contextmanager
    def claiming(self, receiver, now):
        self._answer(f"claim:{receiver}")
        yield None if receiver in self.claimed else FakeClaiming(self, receiver, now)
        self._answer(f"commit:{receiver}")

    def finish(self, id, attempts, status, http_status, due_at, now):
        self._answer()
        row = self.rows.get(id)
        if row is None or row.status != DELIVERING or row.attempts != attempts:
            return None
        self.rows[id] = replace(row, status=status, http_status=http_status)
        self.due_at[id], self.leases[id] = due_at, None
        return self.rows[id]

    @contextmanager
    def sweeping(self):
        self._answer()
        yield not self.sweep_busy

    def expire(self, now):
        self._answer("expire")
        return self._change((row for row in self.rows.values() if row.status == PENDING and self._expired(row, now)), EXPIRED)

    def routes(self):
        self._answer()
        return tuple(dict.fromkeys((row.kind, row.sender, row.receiver, row.name) for row in self.rows.values() if row.status == PENDING))

    def cancel_route(self, kind, sender, receiver, name, now):
        self._answer("cancel_route")
        route = (kind, sender, receiver, name)
        return self._change(
            (row for row in self.rows.values() if row.status == PENDING and (row.kind, row.sender, row.receiver, row.name) == route),
            CANCELLED,
        )

    def forget(self, now):
        self._answer("forget")
        self.forgotten.append(now)

    def _published(self, publisher, key, now):
        publication, at = self.publications.get((publisher, key), (None, now - DAY))
        return publication if now - at < DAY else None

    def _full(self, sender, receiver):
        """`receiver` waits for as many as the caps let it, in all or from `sender`."""
        waiting = [row for row in self.rows.values() if row.status == PENDING and row.receiver == receiver]
        return len(waiting) >= self.most_waiting or sum(row.sender == sender for row in waiting) >= self.most_from_one

    def _due(self, row, now):
        """Pending, its retry time passed, and not past its `max_wait`."""
        due_at = self.due_at.get(row.id)
        return row.status == PENDING and (due_at is None or due_at <= now) and not self._expired(row, now)

    def _open(self, receiver, now):
        """Enabled, and with fewer than `MOST_IN_FLIGHT` attempts in flight on a live lease."""
        live = sum(row.receiver == receiver and row.status == DELIVERING and not self._lost(row, now) for row in self.rows.values())
        return receiver not in self.disabled and live < MOST_IN_FLIGHT

    def _lost(self, row, now):
        """In flight on a lease that has run out."""
        lease = self.leases.get(row.id)
        return row.status == DELIVERING and lease is not None and lease <= now

    def _expired(self, row, now):
        job = self.jobs.get(row.id)
        return job is not None and job.expires_at <= now

    def _change(self, rows, status):
        changed = [replace(row, status=status) for row in list(rows)]
        for row in changed:
            self.rows[row.id] = row
        return tuple(changed)

    def _answer(self, what=None):
        if self.down or what in self.failing:
            raise Unavailable()


class FakeClaiming:
    """One receiver's deliveries while this dispatcher holds `claim:<receiver>`."""

    def __init__(self, queue, receiver, now):
        self.queue, self.receiver, self.now = queue, receiver, now

    def put_back(self):
        self.queue._answer()
        lost = [row for row in self._mine() if self.queue._lost(row, self.now)]
        failed = []
        for row in lost:
            status = FAILED if row.attempts >= MOST_ATTEMPTS else PENDING
            self.queue.rows[row.id] = replace(row, status=status)
            self.queue.due_at[row.id], self.queue.leases[row.id] = self.now, None
            if status == FAILED:
                failed.append(self.queue.rows[row.id])
        return tuple(failed)

    def in_flight(self):
        self.queue._answer()
        return sum(row.status == DELIVERING for row in self._mine())

    def candidates(self, limit):
        self.queue._answer()
        return tuple(self.queue.jobs[row.id] for row in self._mine() if self.queue._due(row, self.now))[:limit]

    def cancel(self, ids):
        self.queue._answer()
        return self.queue._change((row for row in self._mine() if row.id in ids and row.status == PENDING), CANCELLED)

    def paced(self, balance):
        self.queue._answer()
        wait = self.queue.balances.get(balance)
        return None if not wait else wait

    def wait(self, id, until):
        self.queue._answer()
        self.queue.due_at[id] = until

    def take(self, ids, now):
        self.queue._answer()
        taken = {}
        for row in self._mine():
            if row.id in ids and row.status == PENDING and not self.queue._expired(row, now):
                self.queue.rows[row.id] = replace(row, status=DELIVERING, attempts=row.attempts + 1)
                self.queue.leases[row.id] = now + LEASE
                taken[row.id] = row.attempts + 1
        return taken

    def _mine(self):
        return [row for row in self.queue.rows.values() if row.receiver == self.receiver]


class FakeCallbackTokens:
    """A token for each receiver, `token-for-<receiver>` unless `tokens` names one; none for those in `none_for`. With
    `clock`, each call moves it on by `slow` seconds, as a slow Keycloak would."""

    def __init__(self, tokens=None, none_for=(), clock=None, slow=0):
        self.tokens, self.none_for, self.asked = dict(tokens or {}), set(none_for), []
        self.clock, self.slow = clock, slow

    def token_for(self, receiver):
        self.asked.append(receiver)
        if self.clock is not None:
            self.clock.advance(self.slow)
        return None if receiver in self.none_for else self.tokens.get(receiver, f"token-for-{receiver}")


class FakeCallbacks:
    """Answers each URL with the status in `answers`; a URL not there, or answered None, gets no answer in time. Every
    call is kept in `posts` as `(url, token, body)`."""

    def __init__(self, answers=None):
        self.answers, self.posts = dict(answers or {}), []

    def post(self, url, token, body):
        self.posts.append((url, token, body))
        return self.answers.get(url)
