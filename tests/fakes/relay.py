from contextlib import contextmanager
from dataclasses import dataclass, replace

from app.kernel.errors import Unavailable
from app.kernel.logic.refill import MICRO, refilled, wait_for
from app.modules.relay.application.ports.queue import Accepted, Lines, Publication
from app.modules.relay.domain.delivery import (
    CANCELLED,
    DELIVERED,
    DELIVERING,
    EXPIRED,
    FAILED,
    JOB,
    LEASE,
    MOST_A_PAGE,
    MOST_ATTEMPTS,
    MOST_FROM_ONE,
    MOST_IN_FLIGHT,
    MOST_SUBSCRIPTIONS,
    MOST_WAITING,
    PENDING,
    Record,
    Skip,
    Subscription,
    Waiting,
)
from app.modules.relay.domain.errors import CreditsShort, QueueFull, TooManySubscriptions

DAY = 24 * 60 * 60
GIVEN_BACK = (FAILED, EXPIRED, CANCELLED)


class FakePeers:
    """The apps the relay can see, by name; any other does not exist. Reading one named in `unreadable` raises
    `Unavailable`, as a database that fails would; one named in `broken` raises a `RuntimeError`, as a stored
    definition that cannot be read would."""

    def __init__(self, peers=(), unreadable=(), broken=()):
        self.peers, self.unreadable, self.broken = {peer.name: peer for peer in peers}, set(unreadable), set(broken)

    def get(self, name):
        if name in self.unreadable:
            raise Unavailable()
        if name in self.broken:
            raise RuntimeError("A stored definition cannot be read.")
        return self.peers.get(name)


@dataclass(frozen=True)
class Queued:
    """A job as it sits in the queue: its status and attempts, when a retry is due (None: at once), when the lease
    of the attempt in flight ends, what it spent of its sender's balances, and the publication of an event's copy."""

    job: Waiting
    status: str = PENDING
    attempts: int = 0
    due_at: int | None = None
    lease: int | None = None
    spent: dict | None = None
    publication: str | None = None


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
    `most_waiting` are the caps. `credits` holds the apps' balances as `{(app, name): [amount, capacity, refill, at]}`
    (`at` in epoch microseconds): `accept` takes its spend once a job and `publish` once if it makes a copy, from the
    sender's own, passing over a name it does not hold; what a job spent is in `spent` by ID, and what a publication
    spent in `paid` as `{id: (publisher, spent)}` (which may be given); a job made failed, expired or cancelled gives
    it back, as `refund_publications` does a publication that has copies, all of them failed, expired or cancelled,
    each once, never above capacity. `steps` lists the sweep's steps in the order run, and a claim's `wait_routes` and
    `paced`. `down=True` makes every call raise `Unavailable`. `disabled` names the receivers `due` passes over;
    `claimed` the receivers another dispatcher is claiming for; `sweep_busy` that another process holds the sweep; a
    claim paces from the receiver's own `credits`, `read` lists the names of each `paces` call, and `paced` the names
    of each call that took. `delivered_at` holds when each
    delivery was delivered. `forgotten` lists each time `forget` ran. `failing` names calls
    that raise `Unavailable`: a method's name, `claim:<receiver>` for the start of one receiver's claim, or
    `commit:<receiver>` for its commit (the fake's changes are not undone). `step`, when given, is the most rows one
    `expire` or `cancel_route` changes. `kept` holds the lines left for a dispatcher to write, oldest first: the ID of
    each delivery a sender's `cancel` stopped, and a `Skip` for each publish that left a subscriber out; `lines` hands
    them out once."""

    def __init__(
        self,
        records=(),
        down=False,
        credits=None,
        most_from_one=MOST_FROM_ONE,
        most_waiting=MOST_WAITING,
        queued=(),
        disabled=(),
        claimed=(),
        sweep_busy=False,
        failing=(),
        keys=None,
        publications=None,
        paid=None,
        step=None,
    ):
        self.rows = {record.id: record for record in records}
        self.jobs, self.keys, self.due_at, self.leases = {}, dict(keys or {}), {}, {}
        self.publications = dict(publications or {})
        self.down, self.most_from_one, self.most_waiting = down, most_from_one, most_waiting
        self.credits = {held: list(row) for held, row in (credits or {}).items()}
        self.spent, self.paid, self.refunded, self.steps = {}, dict(paid or {}), set(), []
        self.disabled, self.claimed, self.sweep_busy = set(disabled), set(claimed), sweep_busy
        self.forgotten, self.failing, self.step = [], set(failing), step
        self.delivered_at, self.paced, self.read, self.kept = {}, [], [], []
        for entry in queued:
            self.add(entry)

    def add(self, entry):
        """Queues a `Queued` as it stands, after every row already held."""
        job = entry.job
        self.jobs[job.id] = job
        self.rows[job.id] = Record(
            job.id, job.kind, job.sender, job.receiver, job.name, entry.status, entry.attempts, None, entry.publication
        )
        self.due_at[job.id], self.leases[job.id] = entry.due_at, entry.lease
        if entry.spent:
            self.spent[job.id] = dict(entry.spent)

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
        each = self._take(jobs[0].sender, spend, len(jobs), now)
        for job in jobs:
            self.jobs[job.id] = job
            self.rows[job.id] = Record(job.id, job.kind, job.sender, job.receiver, job.name, PENDING, 0, None, None)
            if each:
                self.spent[job.id] = each
        accepted = Accepted({job.receiver: job.id for job in jobs}, {name: amount * len(jobs) for name, amount in each.items()})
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
        charged = self._take(publisher, spend, 1, now) if made else {}
        if charged:
            self.paid[publication] = (publisher, charged)
        for copy in made:
            self.jobs[copy.id] = copy
            self.rows[copy.id] = Record(copy.id, copy.kind, publisher, copy.receiver, event, PENDING, 0, None, publication)
        answer = Publication(publication, len(made), tuple(copy.receiver for copy in copies if copy not in made), charged)
        if answer.full:
            self.kept.append(Skip(publication, publisher, event, answer.full))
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
        changed = self._change((row for row in self.get(sender, ids) if row.status == PENDING), CANCELLED, now)
        self.kept += [row.id for row in changed]
        return changed

    def lines(self, most):
        self._answer("lines")
        taken, self.kept = self.kept[:most], self.kept[most:]
        skips = tuple(one for one in taken if isinstance(one, Skip))
        return Lines(tuple(self.rows[one] for one in taken if not isinstance(one, Skip) and one in self.rows), skips)

    def due(self, now, limit):
        """Those with the fewest attempts in flight on a live lease first, then oldest first."""
        self._answer()
        found = [
            row.receiver for row in self.rows.values() if self._lost(row, now) or (self._due(row, now) and self._open(row.receiver, now))
        ]
        return tuple(sorted(dict.fromkeys(found), key=lambda receiver: self._live(receiver, now)))[:limit]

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
        if status == DELIVERED:
            self.delivered_at[id] = now
        self._give_back([self.rows[id]], now)
        return self.rows[id]

    def release(self, id, attempts, now):
        self._answer("release")
        row = self.rows.get(id)
        if row is None or row.status != DELIVERING or row.attempts != attempts:
            return None
        self.rows[id] = replace(row, status=PENDING, attempts=attempts - 1)
        self.due_at[id], self.leases[id] = now, None
        return self.rows[id]

    @contextmanager
    def sweeping(self):
        self._answer()
        yield not self.sweep_busy

    def expire(self, now):
        self._answer("expire")
        self.steps.append("expire")
        found = [row for row in self.rows.values() if row.status == PENDING and self._expired(row, now)]
        return self._change(found[: self.step], EXPIRED, now)

    def routes(self):
        self._answer()
        return tuple(dict.fromkeys((row.kind, row.sender, row.receiver, row.name) for row in self.rows.values() if row.status == PENDING))

    def cancel_route(self, kind, sender, receiver, name, now):
        self._answer("cancel_route")
        self.steps.append("cancel_route")
        route = (kind, sender, receiver, name)
        found = [row for row in self.rows.values() if row.status == PENDING and (row.kind, row.sender, row.receiver, row.name) == route]
        return self._change(found[: self.step], CANCELLED, now)

    def refund_publications(self, now):
        self._answer("refund_publications")
        self.steps.append("refund_publications")
        given = 0
        for publication, (publisher, spent) in sorted(self.paid.items()):
            statuses = {row.status for row in self.rows.values() if row.publication == publication}
            if publication not in self.refunded and statuses and statuses <= set(GIVEN_BACK):
                self.refunded.add(publication)
                self._give(publisher, spent, now)
                given += 1
        return given

    def forget(self, now):
        self._answer("forget")
        self.steps.append("forget")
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
        return receiver not in self.disabled and self._live(receiver, now) < MOST_IN_FLIGHT

    def _live(self, receiver, now):
        """The receiver's attempts in flight on a live lease."""
        return sum(row.receiver == receiver and row.status == DELIVERING and not self._lost(row, now) for row in self.rows.values())

    def _lost(self, row, now):
        """In flight on a lease that has run out."""
        lease = self.leases.get(row.id)
        return row.status == DELIVERING and lease is not None and lease <= now

    def _expired(self, row, now):
        job = self.jobs.get(row.id)
        return job is not None and job.expires_at <= now

    def _change(self, rows, status, now):
        changed = [replace(row, status=status) for row in list(rows)]
        for row in changed:
            self.rows[row.id] = row
        self._give_back(changed, now)
        return tuple(changed)

    def _take(self, app, spend, times, now):
        """What one job, or the publish, spent of `app`'s balances that exist; CreditsShort, taking nothing, when they
        hold less than `times` that, with the seconds until they all would (None if one never will, or is asked more
        than it can hold)."""
        held = {name: self.credits[app, name] for name in spend if (app, name) in self.credits}
        wanted = {name: spend[name] * times for name in held}
        if any(wanted[name] > capacity for name, (_, capacity, _, _) in held.items()):
            raise CreditsShort(None)
        now_held = {name: refilled(amount, capacity, refill, at, now * MICRO) for name, (amount, capacity, refill, at) in held.items()}
        waits = [
            wait_for(amount, wanted[name], capacity, refill, at, now * MICRO)
            for name, (amount, capacity, refill, at) in held.items()
            if now_held[name][0] < wanted[name]
        ]
        if waits:
            raise CreditsShort(None if None in waits else max(waits))
        for name, (_, capacity, refill, _) in held.items():
            self.credits[app, name] = [now_held[name][0] - wanted[name], capacity, refill, now_held[name][1]]
        return {name: spend[name] for name in held}

    def _pace(self, app, name, now):
        """0 when 1 was taken from `app`'s balance `name`, or there is none; else the seconds until it would hold 1,
        None when it never would by itself."""
        if (app, name) not in self.credits:
            return 0
        amount, capacity, refill, at = self.credits[app, name]
        held, refilled_at = refilled(amount, capacity, refill, at, now * MICRO)
        if capacity < 1 or held < 1:
            return None if capacity < 1 else wait_for(amount, 1, capacity, refill, at, now * MICRO)
        self.credits[app, name] = [held - 1, capacity, refill, refilled_at]
        return 0

    def _give_back(self, rows, now):
        """What each job made failed, expired or cancelled spent, given back once."""
        for row in rows:
            if row.kind == JOB and row.status in GIVEN_BACK and row.id in self.spent and row.id not in self.refunded:
                self.refunded.add(row.id)
                self._give(row.sender, self.spent[row.id], now)

    def _give(self, app, amounts, now):
        for name, amount in amounts.items():
            if (app, name) in self.credits:
                held, capacity, refill, at = self.credits[app, name]
                held, at = refilled(held, capacity, refill, at, now * MICRO)
                self.credits[app, name] = [min(held + amount, capacity), capacity, refill, at]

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
        self.queue._give_back(failed, self.now)
        return tuple(failed)

    def in_flight(self):
        self.queue._answer()
        return sum(row.status == DELIVERING for row in self._mine())

    def candidates(self, limit, passed=()):
        self.queue._answer()
        due = (row for row in self._mine() if self.queue._due(row, self.now) and row.id not in passed)
        return tuple(self.queue.jobs[row.id] for row in due)[:limit]

    def cancel(self, ids):
        self.queue._answer()
        return self.queue._change((row for row in self._mine() if row.id in ids and row.status == PENDING), CANCELLED, self.now)

    def paces(self, balances):
        """What each of the receiver's balances of these names holds now, and the seconds until it would hold 1 again
        once that is spent."""
        self.queue._answer()
        self.queue.read.append(tuple(balances))
        found, now = {}, self.now * MICRO
        for name in balances:
            if (self.receiver, name) in self.queue.credits:
                amount, capacity, refill, at = self.queue.credits[self.receiver, name]
                held, clock = refilled(amount, capacity, refill, at, now)
                whole = max(held, 0)
                found[name] = (whole, wait_for(held - whole, 1, capacity, refill, clock, now) if capacity >= 1 else None)
        return found

    def paced(self, balances):
        """Takes 1 for each name in turn from the receiver's balance of that name, as `credits` holds it."""
        self.queue._answer()
        self.queue.paced.append(tuple(balances))
        self.queue.steps.append("paced")
        return tuple(self.queue._pace(self.receiver, name, self.now) for name in balances)

    def wait(self, id, until):
        self.queue._answer()
        self.queue.due_at[id] = until

    def wait_routes(self, jobs, events, until, passed=()):
        self.queue._answer()
        self.queue.steps.append("wait_routes")
        for row in self._mine():
            routed = row.name in jobs if row.kind == JOB else (row.sender, row.name) in events
            if routed and row.id not in passed and self.queue._due(row, self.now):
                self.queue.due_at[row.id] = until

    def rest(self, until):
        self.queue._answer()
        for row in self._mine():
            if self.queue._due(row, self.now):
                self.queue.due_at[row.id] = until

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
    """A token for each receiver, `token-for-<receiver>` unless `tokens` names one; none for those in `none_for`, as
    when Keycloak refuses one. `down=True` makes every call raise `Unavailable`, as a Keycloak that does not answer.
    With `clock`, each call moves it on by `slow` seconds, as a slow Keycloak would."""

    def __init__(self, tokens=None, none_for=(), clock=None, slow=0, down=False):
        self.tokens, self.none_for, self.asked = dict(tokens or {}), set(none_for), []
        self.clock, self.slow, self.down = clock, slow, down

    def token_for(self, receiver):
        self.asked.append(receiver)
        if self.clock is not None:
            self.clock.advance(self.slow)
        if self.down:
            raise Unavailable()
        return None if receiver in self.none_for else self.tokens.get(receiver, f"token-for-{receiver}")


class FakeCallbacks:
    """Answers each URL with the status in `answers`; a URL not there, or answered None, gets no answer in time. Every
    call is kept in `posts` as `(url, token, body)`."""

    def __init__(self, answers=None):
        self.answers, self.posts = dict(answers or {}), []

    def post(self, url, token, body):
        self.posts.append((url, token, body))
        return self.answers.get(url)
