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
    MOST_IN_FLIGHT,
    PACE_WAIT,
    RECEIVERS_A_ROUND,
    DeliveryRules,
    Record,
    Subscription,
    Waiting,
)
from app.modules.relay.domain.peer import Peer


class DispatchService:
    """What a dispatcher claims, what came of each attempt, and the sweep. Consent, an event copy's subscription and
    whether the apps are enabled are read again at every claim and every sweep, never kept from the send."""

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
        turn, oldest first, until the room is used. The callback token of a receiver that exists and is enabled is
        fetched before its claim begins, so no lock waits on Keycloak; time is read after it. Under the claim, lapsed
        leases are put back and deliveries that lost their consent cancelled whatever the token; with no token nothing
        is taken, and no pace paid. A receiver whose claim another dispatcher holds is passed over. A claim's attempts are handed out, and
        what it made final recorded, only once its transaction has committed. When the database fails, what was already
        committed is handed out; with nothing, the failure is raised. Reading an app counts as the database.
        `Outcomes.record` never raises, and the token comes back None rather than raise."""
        if room <= 0:
            return ()
        attempts: list[Attempt] = []
        peers: dict[str, Peer | None] = {}
        for receiver in self._queue.due(self._now(), RECEIVERS_A_ROUND):
            if len(attempts) >= room:
                break
            claimed: list[Attempt] = []
            final: list[Record] = []
            try:
                to = self._peer(receiver, peers)
                token = self._tokens.token_for(receiver) if to is not None and not to.disabled else None
                now = self._now()
                with self._queue.claiming(receiver, now) as claiming:
                    if claiming is not None:
                        claimed = self._claim_for(claiming, receiver, token, room - len(attempts), now, peers, final)
            except Unavailable:
                if not attempts:
                    raise
                break
            attempts += claimed
            for record in final:
                self._outcomes.record(record)
        return tuple(attempts)

    def deliver(self, attempt: Attempt) -> Record | None:
        """Posts the attempt and writes its result: `delivered` on a 2xx, otherwise pending for a retry or `failed`
        after the last. None when the attempt's lease was lost meanwhile: then nothing is written."""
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
        """Expires what waited past its `max_wait`, cancels what lost its sender or consent, gives back what each
        publication none of whose copies was delivered spent, forgets what is old, and returns how many it expired and
        cancelled; None, with nothing done, when another process is sweeping. What each
        step made final is recorded as soon as that step is done, so a later failure loses none of its lines."""
        with self._queue.sweeping() as mine:
            if not mine:
                return None
            now, peers = self._now(), {}
            expired = self._queue.expire(now)
            for record in expired:
                self._outcomes.record(record)
            cancelled = 0
            for kind, sender, receiver, name in self._queue.routes():
                if self._endpoint(kind, sender, receiver, name, peers) is None:
                    changed = self._queue.cancel_route(kind, sender, receiver, name, now)
                    for record in changed:
                        self._outcomes.record(record)
                    cancelled += len(changed)
            self._queue.refund_publications(now)
            self._queue.forget(now)
            return len(expired), cancelled

    def _claim_for(
        self,
        claiming: Claiming,
        receiver: str,
        token: str | None,
        room: int,
        now: int,
        peers: dict[str, Peer | None],
        final: list[Record],
    ) -> list[Attempt]:
        """Under the receiver's claim: lost leases put back, then its due deliveries that still have consent taken, up
        to its free places and `room`, when there is a token and their pace, if any, is paid; those that lost it
        cancelled, and those whose pace is short left to wait. A disabled receiver gets nothing, and its deliveries
        wait. Every delivery made final is added to `final`."""
        final += claiming.put_back()
        to = self._peer(receiver, peers)
        places = min(MOST_IN_FLIGHT - claiming.in_flight(), room)
        if (to is not None and to.disabled) or places <= 0:
            return []
        chosen: list[tuple[Waiting, str, str | None]] = []
        held: dict[str, tuple[int, int | None]] = {}
        left: dict[str, int] = {}
        while len(chosen) < places:
            asked = places - len(chosen)
            found = claiming.candidates(asked, tuple(job.id for job, _, _ in chosen))
            going = self._addressed(claiming, found, receiver, to, peers, final)
            if token is None:
                return []
            waited = self._shared(claiming, going, held, left, chosen, now)
            if len(found) < asked or not waited:
                break
        ready = self._paced(claiming, chosen, held, now)
        taken = claiming.take(tuple(job.id for job, _ in ready), now) if ready else {}
        return [
            Attempt(job.id, receiver, taken[job.id], url, token, DeliveryRules.body(job, taken[job.id]))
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
        going: list[tuple[Waiting, str, str | None]],
        held: dict[str, tuple[int, int | None]],
        left: dict[str, int],
        chosen: list[tuple[Waiting, str, str | None]],
        now: int,
    ) -> bool:
        """Adds to `chosen` each of these deliveries whose pace, if any, the receiver's balance of that name can still
        pay, oldest first, counting down `left` across the claim's reads; the balances are read once each, without a
        lock, into `held`. A delivery left short makes every due delivery of its route (kind, sender, name) wait, with
        no attempt counted, until the balance would hold a credit, or `PACE_WAIT` when it never would by itself. True
        when a route was made to wait."""
        unread = tuple(sorted({pace for _, _, pace in going if pace and pace not in held}))
        if unread:
            read = claiming.paces(unread)
            held.update(read)
            left.update({name: amount for name, (amount, _) in read.items()})
        short: dict[tuple[str, str, str], int | None] = {}
        for job, url, pace in going:
            if pace in left and left[pace] <= 0:
                short.setdefault((job.kind, job.sender, job.name), held[pace][1])
                continue
            if pace in left:
                left[pace] -= 1
            chosen.append((job, url, pace))
        for (kind, sender, name), wait in short.items():
            claiming.wait_route(kind, sender, name, now + (PACE_WAIT if wait is None else wait))
        return bool(short)

    def _paced(
        self, claiming: Claiming, chosen: list[tuple[Waiting, str, str | None]], held: dict[str, tuple[int, int | None]], now: int
    ) -> list[tuple[Waiting, str]]:
        """Each chosen delivery and its URL, once the credits of those paced are taken, in one call that locks the
        balances last; one found short there after all waits alone."""
        paying = tuple(pace for _, _, pace in chosen if pace in held)
        waits = iter(claiming.paced(paying) if paying else ())
        taken = []
        for job, url, pace in chosen:
            wait = next(waits) if pace in held else 0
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
