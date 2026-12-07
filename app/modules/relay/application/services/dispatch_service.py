import logging
from collections.abc import Callable

from app.kernel.errors import Unavailable
from app.kernel.time import Clock
from app.modules.relay.application.ports.callback_tokens import CallbackTokens
from app.modules.relay.application.ports.callbacks import Callbacks
from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.application.ports.peers import Peers
from app.modules.relay.application.ports.queue import Claiming, Queue
from app.modules.relay.application.ports.subscriptions import Subscriptions
from app.modules.relay.contract import Attempt
from app.modules.relay.domain.delivery import (
    DELIVERED,
    EVENT,
    JOB,
    LEASE,
    LEASE_LEFT,
    LINES_A_STEP,
    LONGEST_ROUND,
    MOST_IN_FLIGHT,
    MOST_LINES_KEPT,
    PACE_WAIT,
    RECEIVERS_A_ROUND,
    TOKEN_WAIT,
    DeliveryRules,
    Record,
    Subscription,
    Waiting,
)
from app.modules.relay.domain.peer import Peer

log = logging.getLogger(__name__)


class DispatchService:
    """What a dispatcher claims, what came of each attempt, and the sweep. Consent, an event copy's subscription and
    whether the apps are enabled are read again at every claim, at every sweep and just before every post, never kept
    from the send nor from the claim."""

    def __init__(
        self,
        peers: Peers,
        queue: Queue,
        subscriptions: Subscriptions,
        tokens: CallbackTokens,
        callbacks: Callbacks,
        outcomes: Outcomes,
        clock: Clock,
    ):
        self._peers, self._queue, self._subscriptions, self._tokens, self._callbacks = peers, queue, subscriptions, tokens, callbacks
        self._outcomes, self._clock = outcomes, clock

    def claim(self, room: int) -> tuple[Attempt, ...]:
        """Up to `room` attempts, at most `MOST_IN_FLIGHT` in flight to any one receiver, visiting the receivers due in
        turn, as `Queue.due` lists them, until the room is used or `LONGEST_ROUND` seconds have passed since the round
        began, so no attempt is handed out long after its lease began. A round reads each app once; `deliver` reads
        again before it posts. The callback token of a
        receiver that exists and is enabled is fetched before its claim begins, so no lock waits on Keycloak; time is
        read after it. Under the claim, lapsed leases are put back and deliveries that lost their consent cancelled
        whatever the token; with no token nothing is taken, and no pace paid. When Keycloak refuses a token, the
        receiver's due deliveries wait `TOKEN_WAIT` seconds, so it does not come first in every round; when Keycloak
        does not answer, the round ends after that receiver's claim, so no further receiver waits on it. A receiver
        whose claim another dispatcher holds is passed over. A claim's attempts are handed out, and what it made final
        recorded, only once its transaction has committed. A receiver whose claim fails, for any reason, is passed over
        and the round goes on; only when every receiver visited failed and nothing was claimed is the last failure
        raised. Reading an app counts as the database. What one receiver's claim made final is recorded in one call,
        which never raises."""
        if room <= 0:
            return ()
        began = self._now()
        attempts: list[Attempt] = []
        peers: dict[str, Peer | None] = {}
        visited, failures = 0, []
        for receiver in self._queue.due(began, RECEIVERS_A_ROUND):
            if len(attempts) >= room or self._now() - began >= LONGEST_ROUND:
                break
            visited += 1
            final: list[Record] = []
            try:
                claimed, unanswered = self._visit(receiver, room - len(attempts), peers, final)
            except Exception as error:
                log.warning("The claim for %s raised %s; it was passed over this round.", receiver, type(error).__name__)
                failures.append(error)
                continue
            attempts += claimed
            if final:
                self._outcomes.records(tuple(final))
            if unanswered:
                break
        if failures and len(failures) == visited and not attempts:
            raise failures[-1]
        return tuple(attempts)

    def deliver(self, attempt: Attempt) -> Record | None:
        """Reads again whether the delivery is still allowed, then posts the attempt and writes its result:
        `delivered` on a 2xx, otherwise pending for a retry or `failed` after the last. None when the attempt's lease
        was lost meanwhile: then nothing is written.

        One that is no longer allowed, or no longer goes to the address it was claimed for, is not posted: it is put
        back to wait, due at once and this attempt not counted (the record returned then holds one attempt fewer than
        the attempt's number), for the next claim or sweep to cancel, or to take again if it is allowed by then. A
        pace credit taken for it stays spent. When that cannot be read, the error is raised and nothing is posted or
        written: the lease runs out and the attempt counts.

        An attempt with `LEASE_LEFT` seconds or less of its lease left once that is read is not made: None, and
        nothing posted or written; its lease runs out and it is put back, the attempt counted."""
        if not self._allowed(attempt):
            return self._queue.release(attempt.id, attempt.number, self._now())
        if attempt.lease_until - self._now() <= LEASE_LEFT:
            return None
        status = self._callbacks.post(attempt.url, attempt.token, attempt.body.encode())
        now = self._now()
        if status is not None and 200 <= status < 300:
            after, due_at = DELIVERED, None
        else:
            after, due_at = DeliveryRules.after_failure(attempt.number, now)
        record = self._queue.finish(attempt.id, attempt.number, after, status, due_at, now)
        if record is not None and due_at is None:
            self._outcomes.record(record)
        return record

    def sweep(self) -> tuple[int, int] | None:
        """Writes the lines the API kept (those of an app's cancels and of a publish's skips), expires what waited
        past its `max_wait`, cancels what lost its sender or consent (a job gives back what it spent as it is made
        final), gives back what each publication spent once all of its copies are failed, expired or cancelled, forgets
        what is old, and returns how many it expired and cancelled; None, with nothing done, when another process is
        sweeping. Expiring and cancelling go a bounded step at a time, each a transaction of its own, until a step
        changes nothing; what each step made final is recorded, in one call, as soon as that step is done, so a later
        failure loses none of its lines."""
        with self._queue.sweeping() as mine:
            if not mine:
                return None
            self._write_kept()
            now, peers = self._now(), {}
            expired = self._stepped(lambda: self._queue.expire(now))
            cancelled = 0
            for kind, sender, receiver, name in self._queue.routes():
                if self._endpoint(kind, sender, receiver, name, peers) is None:
                    cancelled += self._stepped(lambda: self._queue.cancel_route(kind, sender, receiver, name, now))
            self._queue.refund_publications(now)
            self._queue.forget(now)
            return expired, cancelled

    def _write_kept(self) -> None:
        """Takes the lines the API kept, `LINES_A_STEP` at a time, and writes each step's once it is taken: a line
        taken is no longer kept, so one the log server does not take is lost. It takes no more in one sweep than may
        be kept, `MOST_LINES_KEPT`; what the API keeps meanwhile is left to the next."""
        for _ in range(MOST_LINES_KEPT // LINES_A_STEP):
            kept = self._queue.lines(LINES_A_STEP)
            if kept.cancelled:
                self._outcomes.records(kept.cancelled)
            if kept.skips:
                self._outcomes.skipped(kept.skips)
            if len(kept.cancelled) + len(kept.skips) < LINES_A_STEP:
                return

    def _allowed(self, attempt: Attempt) -> bool:
        """Whether, read now, the delivery may still be posted to the attempt's URL: its sender enabled, its receiver
        enabled, the consent (and for an event's copy the subscription) still there, and the endpoint it goes to still
        declared at that address. Every app and the subscription are read anew, not kept from the claim."""
        peers: dict[str, Peer | None] = {}
        endpoint = self._endpoint(attempt.kind, attempt.sender, attempt.receiver, attempt.name, peers)
        to = self._peer(attempt.receiver, peers)
        if endpoint is None or to is None or to.disabled:
            return False
        address = to.address(endpoint)
        return address is not None and address[0] == attempt.url

    def _stepped(self, step: Callable[[], tuple[Record, ...]]) -> int:
        """Runs `step` until it changes nothing, recording what each run made final; how many it made final in all."""
        made = 0
        while changed := step():
            self._outcomes.records(changed)
            made += len(changed)
        return made

    def _visit(self, receiver: str, room: int, peers: dict[str, Peer | None], final: list[Record]) -> tuple[list[Attempt], bool]:
        """One receiver's claim, its token fetched first: the attempts it claimed, handed back only once its
        transaction has committed, and whether Keycloak did not answer for the token."""
        to = self._peer(receiver, peers)
        token, refused, unanswered = None, False, False
        if to is not None and not to.disabled:
            try:
                token = self._tokens.token_for(receiver)
                refused = token is None
            except Unavailable:
                unanswered = True
        now = self._now()
        with self._queue.claiming(receiver, now) as claiming:
            if claiming is None:
                return [], unanswered
            claimed = self._claim_for(claiming, receiver, token, refused, room, now, peers, final)
        return claimed, unanswered

    def _claim_for(
        self,
        claiming: Claiming,
        receiver: str,
        token: str | None,
        refused: bool,
        room: int,
        now: int,
        peers: dict[str, Peer | None],
        final: list[Record],
    ) -> list[Attempt]:
        """Under the receiver's claim: lost leases put back, then its due deliveries that still have consent taken, up
        to its free places and `room`, when there is a token and their pace, if any, is paid; those that lost it
        cancelled, and those whose pace is short left to wait. A disabled receiver gets nothing, and its deliveries
        wait; so do those of a receiver whose token Keycloak `refused`, for `TOKEN_WAIT` seconds. Every delivery made
        final is added to `final`."""
        final += claiming.put_back()
        to = self._peer(receiver, peers)
        places = min(MOST_IN_FLIGHT - claiming.in_flight(), room)
        if (to is not None and to.disabled) or places <= 0:
            return []
        chosen: list[tuple[Waiting, str, str | None]] = []
        held: dict[str, tuple[int, int | None] | None] = {}
        left: dict[str, int] = {}
        subscribed: dict[str, tuple[Subscription, ...]] = {}
        while len(chosen) < places:
            asked = places - len(chosen)
            found = claiming.candidates(asked, tuple(job.id for job, _, _ in chosen))
            going = self._addressed(claiming, found, receiver, to, peers, final)
            if token is None or to is None:
                if refused:
                    claiming.rest(now + TOKEN_WAIT)
                return []
            waited = self._shared(claiming, to, going, held, left, chosen, subscribed, now)
            if len(found) < asked or not waited:
                break
        ready = self._paced(claiming, chosen, held, now)
        taken = claiming.take(tuple(job.id for job, _ in ready), now) if ready else {}
        return [
            Attempt(
                job.id,
                receiver,
                taken[job.id],
                url,
                token,
                DeliveryRules.body(job, taken[job.id]),
                now + LEASE,
                job.kind,
                job.sender,
                job.name,
            )
            for job, url in ready
            if job.id in taken
        ]

    def _addressed(
        self,
        claiming: Claiming,
        found: tuple[Waiting, ...],
        receiver: str,
        to: Peer | None,
        peers: dict[str, Peer | None],
        final: list[Record],
    ) -> list[tuple[Waiting, str, str | None]]:
        """Each of these candidates that still has consent, with its URL and pace; the others cancelled."""
        going: list[tuple[Waiting, str, str | None]] = []
        refused = []
        for job in found:
            endpoint = self._endpoint(job.kind, job.sender, receiver, job.name, peers)
            address = None if endpoint is None or to is None else to.address(endpoint)
            if address is None:
                refused.append(job.id)
            else:
                going.append((job, *address))
        if refused:
            final += claiming.cancel(tuple(refused))
        return going

    def _shared(
        self,
        claiming: Claiming,
        to: Peer,
        going: list[tuple[Waiting, str, str | None]],
        held: dict[str, tuple[int, int | None] | None],
        left: dict[str, int],
        chosen: list[tuple[Waiting, str, str | None]],
        subscribed: dict[str, tuple[Subscription, ...]],
        now: int,
    ) -> bool:
        """Adds to `chosen` each of these deliveries whose pace, if any, the receiver's balance of that name can still
        pay, oldest first, counting down `left` across the claim's reads; each pace is read once, without a lock, into
        `held` (None for a name the receiver holds no balance of, which paces nothing). A delivery left short makes
        every due delivery its pace paces wait, in one statement for that pace, with no attempt counted, until the
        balance would hold a credit, or `PACE_WAIT` when it never would by itself: the jobs the receiver takes at an
        endpoint that pace paces, and the copies of the events it hears at one (its subscriptions, read once a claim).
        The deliveries already chosen are left as they are. True when a delivery was made to wait."""
        unread = tuple(sorted({pace for _, _, pace in going if pace and pace not in held}))
        if unread:
            read = claiming.paces(unread)
            held.update({name: read.get(name) for name in unread})
            left.update({name: amount for name, (amount, _) in read.items()})
        short: dict[str, list[Waiting]] = {}
        for job, url, pace in going:
            if pace in left and left[pace] <= 0:
                short.setdefault(pace, []).append(job)
                continue
            if pace in left:
                left[pace] -= 1
            chosen.append((job, url, pace))
        passed = tuple(job.id for job, _, _ in chosen)
        if short and to.name not in subscribed:
            subscribed[to.name] = self._subscriptions.of(to.name)
        for pace, jobs in short.items():
            names = {*to.paced_jobs(pace), *(job.name for job in jobs if job.kind == JOB)}
            heard = {(one.publisher, one.event) for one in subscribed.get(to.name, ()) if to.paced_by(one.endpoint) == pace}
            events = heard | {(job.sender, job.name) for job in jobs if job.kind == EVENT}
            wait = held[pace]
            until = now + (PACE_WAIT if wait is None or wait[1] is None else wait[1])
            claiming.wait_routes(tuple(sorted(names)), tuple(sorted(events)), until, passed)
        return bool(short)

    def _paced(
        self,
        claiming: Claiming,
        chosen: list[tuple[Waiting, str, str | None]],
        held: dict[str, tuple[int, int | None] | None],
        now: int,
    ) -> list[tuple[Waiting, str]]:
        """Each chosen delivery and its URL, once the credits of those paced are taken, in one call that locks the
        balances last. One found short there after all (its balance was read without a lock, and another claim or the
        receiver itself took from it since) waits alone, its route's others left as they are: the next claim finds the
        pace short before any balance is locked and makes them all wait."""
        paying = tuple(pace for _, _, pace in chosen if pace is not None and held.get(pace) is not None)
        waits = iter(claiming.paced(paying) if paying else ())
        taken = []
        for job, url, pace in chosen:
            wait = next(waits) if pace is not None and held.get(pace) is not None else 0
            if wait == 0:
                taken.append((job, url))
            else:
                claiming.wait(job.id, now + (PACE_WAIT if wait is None else wait))
        return taken

    def _endpoint(self, kind: str, sender: str, receiver: str, name: str, peers: dict[str, Peer | None]) -> str | None:
        """Where a delivery of this route goes now; for an event's copy, the receiver's subscription is read anew."""
        subscription: Subscription | None = None
        if kind == EVENT:
            subscription = self._subscriptions.get(receiver, sender, name)
        return DeliveryRules.endpoint(kind, name, self._peer(sender, peers), self._peer(receiver, peers), subscription)

    def _peer(self, name: str, peers: dict[str, Peer | None]) -> Peer | None:
        """The app as it is now, read once a claim or a sweep."""
        if name not in peers:
            peers[name] = self._peers.get(name)
        return peers[name]

    def _now(self) -> int:
        """Epoch seconds."""
        return int(self._clock.now().timestamp())
