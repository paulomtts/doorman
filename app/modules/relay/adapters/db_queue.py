from collections import Counter
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from time import sleep

from sqlmodel import and_, case, col, delete, exists, func, or_, select, union_all, update

from app.kernel.errors import Unavailable
from app.kernel.logic.refill import MICRO, refilled, wait_for
from app.kernel.refill import Refill
from app.modules.relay.application.ports.queue import Accepted, Lines, Publication
from app.modules.relay.domain.delivery import (
    CANCELLED,
    DELIVERED,
    DELIVERING,
    EVENT,
    EXPIRED,
    FAILED,
    JOB,
    LEASE,
    MOST_A_PAGE,
    MOST_ATTEMPTS,
    MOST_FROM_ONE,
    MOST_IN_FLIGHT,
    MOST_LINES_KEPT,
    MOST_WAITING,
    PENDING,
    Record,
    Skip,
    Waiting,
)
from app.modules.relay.domain.errors import CreditsShort, QueueFull
from app.modules.relay.domain.values import DeliveryId, PublicationId
from app.platform.sql import Engine, Session
from app.platform.sql.balances import KEPT_FOR, forget_keys, give, take
from app.platform.sql.locks import holding, try_xact_lock, xact_lock
from app.platform.sql.tables.apps import AppRow
from app.platform.sql.tables.credits import BalanceRow
from app.platform.sql.tables.relay import DeliveryRow, LineRow, PublicationRow
from app.platform.sql.transaction import transaction, written

DAY = 24 * 60 * 60
RECORD_KEPT = 30 * DAY
"""Seconds after a final status that a delivery's record is kept. Its payload is not: the change that makes it final
removes it."""
SWEEP = "relay:sweep"
"""The sweep's lock. An app's own lock is its bare name, which never holds a colon."""
GIVEN_BACK = (FAILED, EXPIRED, CANCELLED)
"""The final statuses in which a job gives back what it spent."""
SWEEP_STEP = 1000
"""Rows one step of the sweep makes final, in a transaction of its own."""
FINISH_PAUSES = (0.5, 1.5)
"""Seconds waited before each new try of an attempt's result, when the database did not answer the one before."""
D = DeliveryRow
P = PublicationRow
L = LineRow


class DbQueue:
    """Deliveries as rows of `deliveries`. Every change of status is one conditional statement that returns what it
    changed, and the one that makes a row final removes its payload; rows changed many at a time are locked in ID
    order first, so two such statements never wait on each other in turn. A send's or a publish's credits are taken in
    the transaction that queues it; a job's are given back in the transaction that makes it failed, expired or
    cancelled, and a publication's by `refund_publications`, once every one of its copies is, so the two never
    disagree.

    Every transaction takes its locks in one order: advisory locks first (a send's or a publish's key, then each
    receiver's `queue:` lock in name order; a claim's `claim:` lock and the sweep's `relay:sweep`, taken without
    waiting), then publication rows by ID, then delivery rows by ID, then balance rows by app and name (names ordered
    as bytes, in the database as in Python), all of them at once and last: a claim gives back what it made final and
    takes its receiver's paces in one walk. Each step of `forget` is a transaction of its own that locks rows of one
    table only.

    The lines a cancel and a publish keep are rows of `outcome_lines`, written last in their transaction. Whoever
    takes or drops them passes over the rows another transaction holds, so no line row is ever waited for."""

    def __init__(self, engine: Engine):
        self._engine = engine

    def answered(self, sender: str, key: str, now: int) -> Accepted | None:
        with transaction(self._engine) as session:
            return self._answered(session, sender, key, now)

    def accept(self, jobs: tuple[Waiting, ...], key: str | None, spend: Mapping[str, int], now: int) -> Accepted:
        """Tried again once when another send under the same key wrote its rows first and its answer is gone by the time
        it is read, which only a key that ends that very second can do."""
        for _ in range(2):
            with transaction(self._engine) as session:
                accepted = self._accept(session, jobs, key, spend, now)
            if accepted is not None:
                return accepted
        raise Unavailable("The send could not be written.")

    def published(self, publisher: str, key: str, now: int) -> Publication | None:
        with transaction(self._engine) as session:
            return self._published(session, publisher, key, now)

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
        """Tried again once, as `accept` is, when another publish under the same key wrote first and its answer is gone
        by the time it is read."""
        for _ in range(2):
            with transaction(self._engine) as session:
                published = self._publish(session, publication, publisher, event, copies, key, spend, now)
            if published is not None:
                return published
        raise Unavailable("The publish could not be written.")

    def get(self, sender: str, ids: tuple[str, ...]) -> tuple[Record, ...]:
        with transaction(self._engine) as session:
            rows = session.exec(select(D).where(col(D.sender) == sender, col(D.id).in_(ids))).all()
            found = {row.id: self._record(row) for row in rows}
        return tuple(found[id] for id in dict.fromkeys(ids) if id in found)

    def page(self, sender: str, status: str | None, publication: str | None, after: str | None) -> tuple[Record, ...]:
        statement = select(D).where(col(D.sender) == sender)
        if status is not None:
            statement = statement.where(col(D.status) == status)
        if publication is not None:
            statement = statement.where(col(D.publication_id) == publication)
        if after is not None:
            statement = statement.where(col(D.id) > after)
        with transaction(self._engine) as session:
            return tuple(self._record(row) for row in session.exec(statement.order_by(col(D.id)).limit(MOST_A_PAGE + 1)))

    def cancel(self, sender: str, ids: tuple[str, ...], now: int) -> tuple[Record, ...]:
        with transaction(self._engine) as session:
            changed = self._made_final(session, (col(D.sender) == sender, col(D.id).in_(ids), col(D.status) == PENDING), CANCELLED, now)
            self._keep(session, [L(delivery_id=record.id) for record in changed])
        by_id = {record.id: record for record in changed}
        return tuple(by_id[id] for id in dict.fromkeys(ids) if id in by_id)

    def lines(self, most: int) -> Lines:
        """The rows are locked, passing over those another transaction holds, then deleted, and what they are about
        read, all in one transaction: two dispatchers never take the same line."""
        with transaction(self._engine) as session:
            taken = session.exec(select(L).order_by(col(L.id)).limit(most).with_for_update(skip_locked=True)).all()
            if not taken:
                return Lines((), ())
            session.exec(delete(L).where(col(L.id).in_([line.id for line in taken])).execution_options(synchronize_session=False))
            stopped = [line.delivery_id for line in taken if line.delivery_id is not None]
            left_out = [line.publication_id for line in taken if line.publication_id is not None]
            deliveries = {row.id: self._record(row) for row in session.exec(select(D).where(col(D.id).in_(stopped)))}
            publications = {row.id: row for row in session.exec(select(P).where(col(P.id).in_(left_out)))}
            skips = tuple(
                Skip(PublicationId(found.id), found.publisher, found.event, tuple(found.skipped or ()))
                for found in (publications[id] for id in left_out if id in publications)
            )
            return Lines(tuple(deliveries[id] for id in stopped if id in deliveries), skips)

    def due(self, now: int, limit: int) -> tuple[str, ...]:
        """One query: receivers with a lapsed lease, and those with a delivery due that are not disabled (a receiver
        with no app row is not) and not already at `MOST_IN_FLIGHT` live leases, by their live leases and then each by
        its oldest such row."""
        lapsed = (
            select(col(D.receiver), func.min(D.accepted_at).label("oldest"))
            .where(col(D.status) == DELIVERING, col(D.lease_until) <= now)
            .group_by(col(D.receiver))
        )
        live = (
            select(col(D.receiver), func.count().label("leases"))
            .where(col(D.status) == DELIVERING, col(D.lease_until) > now)
            .group_by(col(D.receiver))
            .subquery()
        )
        busy = select(live.c.receiver).where(live.c.leases >= MOST_IN_FLIGHT)
        waiting = (
            select(col(D.receiver), func.min(D.accepted_at).label("oldest"))
            .outerjoin(AppRow, col(AppRow.id) == col(D.receiver))
            .where(
                col(D.status) == PENDING,
                col(D.due_at) <= now,
                col(D.expires_at) > now,
                or_(col(AppRow.disabled).is_(None), col(AppRow.disabled).is_(False)),
                col(D.receiver).not_in(busy),
            )
            .group_by(col(D.receiver))
        )
        either = union_all(lapsed, waiting).subquery()
        leases = func.coalesce(func.max(live.c.leases), 0)
        statement = (
            select(either.c.receiver)
            .outerjoin(live, live.c.receiver == either.c.receiver)
            .group_by(either.c.receiver)
            .order_by(leases, func.min(either.c.oldest), either.c.receiver)
            .limit(limit)
        )
        with transaction(self._engine) as session:
            return tuple(session.exec(statement).all())

    @contextmanager
    def claiming(self, receiver: str, now: int) -> Iterator["DbClaiming | None"]:
        with transaction(self._engine) as session:
            if not try_xact_lock(session, f"claim:{receiver}"):
                yield None
                return
            claiming = DbClaiming(self, session, receiver, now)
            yield claiming
            self._refund(session, claiming.final, now)

    def finish(self, id: str, attempts: int, status: str, http_status: int | None, due_at: int | None, now: int) -> Record | None:
        """Tried again after each pause of `FINISH_PAUSES` while the database does not answer, so a short failure
        does not leave the lease to run out and the attempt to be made again."""
        values = dict(status=status, due_at=due_at, lease_until=None) if status == PENDING else _final(status, now)
        statement = (
            update(D)
            .where(col(D.id) == id, col(D.status) == DELIVERING, col(D.attempts) == attempts)
            .values(http_status=http_status, **values)
        )
        for pause in FINISH_PAUSES:
            try:
                return self._finish(statement, status, now)
            except Unavailable:
                sleep(pause)
        return self._finish(statement, status, now)

    def _finish(self, statement, status: str, now: int) -> Record | None:
        with transaction(self._engine) as session:
            changed = self._returned(session, statement)
            if status in GIVEN_BACK:
                self._refund(session, changed, now)
            return self._record(changed[0]) if changed else None

    def release(self, id: str, attempts: int, now: int) -> Record | None:
        """One try, unlike `finish`: see the port."""
        statement = (
            update(D)
            .where(col(D.id) == id, col(D.status) == DELIVERING, col(D.attempts) == attempts)
            .values(status=PENDING, attempts=attempts - 1, due_at=now, lease_until=None)
        )
        with transaction(self._engine) as session:
            changed = self._returned(session, statement)
            return self._record(changed[0]) if changed else None

    @contextmanager
    def sweeping(self) -> Iterator[bool]:
        with holding(self._engine, SWEEP) as mine:
            yield mine

    def expire(self, now: int) -> tuple[Record, ...]:
        with transaction(self._engine) as session:
            return self._made_final(session, (col(D.status) == PENDING, col(D.expires_at) <= now), EXPIRED, now, SWEEP_STEP)

    def routes(self) -> tuple[tuple[str, str, str, str], ...]:
        route = (col(D.kind), col(D.sender), col(D.receiver), col(D.name))
        with transaction(self._engine) as session:
            found = session.exec(select(*route).where(col(D.status) == PENDING).distinct().order_by(*route)).all()
        return tuple((kind, sender, receiver, name) for kind, sender, receiver, name in found)

    def cancel_route(self, kind: str, sender: str, receiver: str, name: str, now: int) -> tuple[Record, ...]:
        route = (col(D.kind) == kind, col(D.sender) == sender, col(D.receiver) == receiver, col(D.name) == name)
        with transaction(self._engine) as session:
            return self._made_final(session, (*route, col(D.status) == PENDING), CANCELLED, now, SWEEP_STEP)

    def refund_publications(self, now: int) -> int:
        """First marks settled, in a transaction of its own, each paid publication not given back that has a delivered
        copy: it can never be given back, so the scan, which the sweep makes every 30 seconds, passes it over from then
        on. Then looks at each paid publication neither given back nor settled that still has a copy, none of whose
        copies is still to be tried or was delivered. Copies only ever move on to a final status, so one found so stays
        so. A publication with no copy left is never given back: its copies, a delivered one among them, may have been
        removed by `forget` while it was kept, so what is left of it is no evidence."""
        weighed = (col(P.refunded).is_(False), col(P.settled).is_(False), col(P.spent).is_not(None))
        delivered = exists().where(col(D.publication_id) == col(P.id), col(D.status) == DELIVERED)
        with transaction(self._engine) as session:
            session.exec(
                update(P)
                .where(_in_order(P, *weighed, delivered), *weighed, delivered)
                .values(settled=True)
                .execution_options(synchronize_session=False)
            )
        unsettled = ~exists().where(col(D.publication_id) == col(P.id), col(D.status).in_((PENDING, DELIVERING, DELIVERED)))
        held = exists().where(col(D.publication_id) == col(P.id))
        due = (*weighed, col(P.copies) > 0, held, unsettled)
        with transaction(self._engine) as session:
            found = session.exec(select(P.id, P.publisher, P.spent).where(*due).order_by(col(P.id)).with_for_update()).all()
            owed = [(id, publisher, spent) for id, publisher, spent in found if spent]
            if owed:
                session.exec(
                    update(P)
                    .where(col(P.id).in_([id for id, _, _ in owed]))
                    .values(refunded=True)
                    .execution_options(synchronize_session=False)
                )
                self._give_back(session, _added([(publisher, spent) for _, publisher, spent in owed]), now)
        return len(owed)

    def forget(self, now: int) -> None:
        """Each step is a transaction of its own that locks its rows in ID order, so it never holds one row while it
        waits for another that a change of status holds. The first removes the payload a final row still has, which
        only a row made final by a version that kept payloads has. A copy is deleted only with every other copy of its
        publication, so a publication is never weighed for a refund with some of its copies gone."""
        old, sibling = now - RECORD_KEPT, D.__table__.alias("sibling")
        younger = or_(sibling.c.finished_at.is_(None), sibling.c.finished_at > old)
        alone = or_(col(D.publication_id).is_(None), ~exists().where(sibling.c.publication_id == col(D.publication_id), younger))
        copies_left = exists().where(col(D.publication_id) == col(P.id))
        steps = (
            update(D).where(_in_order(D, col(D.finished_at).is_not(None), col(D.payload).is_not(None))).values(payload=None),
            delete(D).where(_in_order(D, col(D.finished_at) <= old, alone)),
            delete(P).where(_in_order(P, col(P.accepted_at) <= old, ~copies_left)),
            update(D).where(_in_order(D, col(D.key).is_not(None), col(D.accepted_at) <= now - KEPT_FOR)).values(key=None),
            update(P).where(_in_order(P, col(P.key).is_not(None), col(P.accepted_at) <= now - KEPT_FOR)).values(key=None),
        )
        for step in steps:
            with transaction(self._engine) as session:
                session.exec(step.execution_options(synchronize_session=False))
        with transaction(self._engine) as session:
            forget_keys(session, now - KEPT_FOR + 1)

    def _accept(self, session: Session, jobs: tuple[Waiting, ...], key: str | None, spend: Mapping[str, int], now: int) -> Accepted | None:
        """None when another send under the key wrote first and its answer could not be read back."""
        sender, receivers = jobs[0].sender, sorted({job.receiver for job in jobs})
        if key is not None:
            xact_lock(session, f"send:{sender}:{key}")
        for receiver in receivers:
            xact_lock(session, f"queue:{receiver}")
        if key is not None:
            if (answer := self._answered(session, sender, key, now)) is not None:
                return answer
            held = (col(D.sender) == sender, col(D.key) == key, col(D.accepted_at) <= now - KEPT_FOR)
            session.exec(update(D).where(_in_order(D, *held)).values(key=None).execution_options(synchronize_session=False))
        if self._full(session, sender, receivers):
            raise QueueFull()
        each = self._charged(session, sender, spend, len(jobs), now)
        rows = [
            D(
                id=job.id,
                kind=job.kind,
                sender=sender,
                receiver=job.receiver,
                name=job.name,
                payload=job.payload,
                status=PENDING,
                attempts=0,
                accepted_at=now,
                expires_at=job.expires_at,
                due_at=now,
                key=key,
                spent=each or None,
            )
            for job in jobs
        ]
        if written(session, rows):
            return Accepted({job.receiver: job.id for job in jobs}, {name: amount * len(jobs) for name, amount in each.items()})
        return None if key is None else self._answered(session, sender, key, now)

    def _publish(
        self,
        session: Session,
        publication: PublicationId,
        publisher: str,
        event: str,
        copies: tuple[Waiting, ...],
        key: str | None,
        spend: Mapping[str, int],
        now: int,
    ) -> Publication | None:
        """None when another publish under the key wrote first and its answer could not be read back. A copy carries no
        key: the key is the publication's, so it never meets a job's key in `deliveries`."""
        if key is not None:
            xact_lock(session, f"publish:{publisher}:{key}")
        for receiver in sorted({copy.receiver for copy in copies}):
            xact_lock(session, f"queue:{receiver}")
        if key is not None:
            if (answer := self._published(session, publisher, key, now)) is not None:
                return answer
            held = (col(P.publisher) == publisher, col(P.key) == key, col(P.accepted_at) <= now - KEPT_FOR)
            session.exec(update(P).where(_in_order(P, *held)).values(key=None).execution_options(synchronize_session=False))
        full = self._full(session, publisher, sorted({copy.receiver for copy in copies}))
        made = [copy for copy in copies if copy.receiver not in full]
        skipped = [copy.receiver for copy in copies if copy.receiver in full]
        charged = self._charged(session, publisher, spend, 1, now) if made else {}
        row = P(
            id=publication,
            publisher=publisher,
            event=event,
            key=key,
            copies=len(made),
            skipped=skipped,
            spent=charged or None,
            accepted_at=now,
        )
        rows = [
            D(
                id=copy.id,
                kind=EVENT,
                sender=publisher,
                receiver=copy.receiver,
                name=event,
                publication_id=publication,
                payload=copy.payload,
                status=PENDING,
                attempts=0,
                accepted_at=now,
                expires_at=copy.expires_at,
                due_at=now,
            )
            for copy in made
        ]
        if written(session, [row, *rows]):
            self._keep(session, [L(publication_id=publication)] if skipped else [])
            return Publication(publication, len(made), tuple(skipped), charged)
        return None if key is None else self._published(session, publisher, key, now)

    def _published(self, session: Session, publisher: str, key: str, now: int) -> Publication | None:
        found = session.exec(select(P).where(col(P.publisher) == publisher, col(P.key) == key, col(P.accepted_at) > now - KEPT_FOR)).first()
        if found is None:
            return None
        return Publication(PublicationId(found.id), found.copies, tuple(found.skipped or ()), dict(found.spent or {}))

    def _answered(self, session: Session, sender: str, key: str, now: int) -> Accepted | None:
        rows = session.exec(
            select(D.receiver, D.id, D.spent)
            .where(col(D.sender) == sender, col(D.key) == key, col(D.accepted_at) > now - KEPT_FOR)
            .order_by(col(D.accepted_at), col(D.id))
        ).all()
        if not rows:
            return None
        charged: dict[str, int] = {}
        for _, _, spent in rows:
            for balance, amount in (spent or {}).items():
                charged[balance] = charged.get(balance, 0) + amount
        return Accepted({receiver: DeliveryId(id) for receiver, id, _ in rows}, charged)

    def _full(self, session: Session, sender: str, receivers: list[str]) -> set[str]:
        """The receivers with `MOST_WAITING` pending, or `MOST_FROM_ONE` from `sender`. Only `pending` rows count: what
        is in flight or final waits for nothing."""
        statement = (
            select(col(D.receiver), func.count(), func.sum(case((col(D.sender) == sender, 1), else_=0)))
            .where(col(D.status) == PENDING, col(D.receiver).in_(receivers))
            .group_by(col(D.receiver))
        )
        return {
            receiver
            for receiver, waiting, from_sender in session.exec(statement)
            if waiting >= MOST_WAITING or from_sender >= MOST_FROM_ONE
        }

    def _made_final(self, session: Session, conditions: tuple, status: str, now: int, most: int | None = None) -> tuple[Record, ...]:
        """Makes the rows that meet `conditions` final with `status`, the `most` of lowest ID when given, giving back
        what each job among them spent."""
        changed = self._change(session, conditions, _final(status, now), most=most)
        self._refund(session, changed, now)
        return tuple(self._record(row) for row in changed)

    def _change(
        self, session: Session, conditions: tuple, values: dict, waiting: bool = True, most: int | None = None
    ) -> list[DeliveryRow]:
        """Locks the rows that meet `conditions` in ID order, then changes those that still meet them; without
        `waiting`, passing over the rows another transaction holds. With `most`, only that many of lowest ID: they are
        locked by a statement of their own, since Postgres may run a limited subquery again for each row it updates,
        each time past the rows already changed, and so change them all."""
        if most is not None:
            locked = col(D.id).in_(session.exec(select(D.id).where(*conditions).order_by(col(D.id)).limit(most).with_for_update()).all())
        else:
            locked = _in_order(D, *conditions) if waiting else _free(D, *conditions)
        return self._returned(session, update(D).where(locked, *conditions).values(**values))

    def _returned(self, session: Session, statement) -> list[DeliveryRow]:
        rows = session.exec(statement.returning(D).execution_options(synchronize_session=False)).scalars().all()
        return sorted(rows, key=lambda row: (row.accepted_at, row.id))

    def _charged(self, session: Session, app: str, spend: Mapping[str, int], times: int, now: int) -> dict[str, int]:
        """Takes `times` the spend from those of `app`'s balances that exist, all or nothing; what one took of each.
        CreditsShort when one holds less, or is asked more than its capacity, which no refill ever answers."""
        if not spend:
            return {}
        moved = take(session, app, {name: amount * times for name, amount in spend.items()}, now * MICRO, skip_missing=True)
        if not moved.ok:
            raise CreditsShort(moved.retry_after)
        return {name: spend[name] for name in moved.left}

    def _refund(self, session: Session, rows: list[DeliveryRow], now: int) -> None:
        """Gives back what each of these jobs, just made failed, expired or cancelled, spent, and marks it given back.
        An event's copy gives back nothing on its own: its publication does, once all its copies are final."""
        self._give_back(session, self._owed(session, rows), now)

    def _owed(self, session: Session, rows: list[DeliveryRow]) -> dict[str, dict[str, int]]:
        """Marks given back each of these jobs, just made failed, expired or cancelled, that spent something and was not
        yet given back; what they spent, added up by app and by balance."""
        owed = [row for row in rows if row.kind == JOB and row.status in GIVEN_BACK and row.spent and not row.refunded]
        if owed:
            ids = [row.id for row in owed]
            session.exec(update(D).where(col(D.id).in_(ids)).values(refunded=True).execution_options(synchronize_session=False))
        return _added([(row.sender, row.spent) for row in owed])

    def _give_back(self, session: Session, owed: dict[str, dict[str, int]], now: int) -> None:
        """Gives each app what it is owed, never above a capacity, dropping what a deleted balance would get: app by app
        in name order, and each app's balances in name order, so balances are locked in one order."""
        for app in sorted(owed):
            give(session, app, dict(sorted(owed[app].items())), now * MICRO, skip_missing=True)

    def _keep(self, session: Session, lines: list[LineRow]) -> None:
        """Keeps these lines for a dispatcher, in the caller's transaction, and drops unwritten every line older than
        the newest `MOST_LINES_KEPT`, so the table stays that small when nothing takes them. A row another
        transaction holds is being taken or dropped by it, and is passed over."""
        if not lines:
            return
        session.add_all(lines)
        session.flush()
        oldest_kept = max(line.id for line in lines if line.id is not None) - MOST_LINES_KEPT
        outgrown = select(L.id).where(col(L.id) <= oldest_kept).with_for_update(skip_locked=True)
        session.exec(delete(L).where(col(L.id).in_(outgrown)).execution_options(synchronize_session=False))

    def _record(self, row: DeliveryRow) -> Record:
        publication = None if row.publication_id is None else PublicationId(row.publication_id)
        return Record(
            DeliveryId(row.id), row.kind, row.sender, row.receiver, row.name, row.status, row.attempts, row.http_status, publication
        )


class DbClaiming:
    """One receiver's rows inside a claim's transaction, which holds `claim:<receiver>`."""

    def __init__(self, queue: DbQueue, session: Session, receiver: str, now: int):
        self._queue, self._session, self._receiver, self._now = queue, session, receiver, now
        self.final: list[DeliveryRow] = []
        """The rows this claim made final, whose jobs give back what they spent as the claim ends."""

    def put_back(self) -> tuple[Record, ...]:
        """Passes over the rows another transaction holds, which it is changing (an attempt's result being written), so
        a claim never waits for a delivery row. A last attempt held while the first statement looked is left in flight
        for a later claim to fail, never put back to be tried again."""
        lapsed = (col(D.receiver) == self._receiver, col(D.status) == DELIVERING, col(D.lease_until) <= self._now)
        failed = self._queue._change(self._session, (*lapsed, col(D.attempts) >= MOST_ATTEMPTS), _final(FAILED, self._now), waiting=False)
        again = (*lapsed, col(D.attempts) < MOST_ATTEMPTS)
        self._queue._change(self._session, again, dict(status=PENDING, due_at=self._now, lease_until=None), waiting=False)
        self.final += failed
        return tuple(self._queue._record(row) for row in failed)

    def in_flight(self) -> int:
        statement = select(func.count()).select_from(D).where(col(D.receiver) == self._receiver, col(D.status) == DELIVERING)
        return self._session.exec(statement).one()

    def candidates(self, limit: int, passed: tuple[str, ...] = ()) -> tuple[Waiting, ...]:
        due = (col(D.receiver) == self._receiver, col(D.status) == PENDING, col(D.due_at) <= self._now, col(D.expires_at) > self._now)
        statement = (
            select(D)
            .where(*due, col(D.id).not_in(passed))
            .order_by(col(D.accepted_at), col(D.id))
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return tuple(
            Waiting(DeliveryId(row.id), row.kind, row.sender, row.receiver, row.name, row.payload or "", row.expires_at)
            for row in self._session.exec(statement)
        )

    def cancel(self, ids: tuple[str, ...]) -> tuple[Record, ...]:
        mine = (col(D.receiver) == self._receiver, col(D.id).in_(ids), col(D.status) == PENDING)
        cancelled = self._queue._change(self._session, mine, _final(CANCELLED, self._now))
        self.final += cancelled
        return tuple(self._queue._record(row) for row in cancelled)

    def paces(self, balances: tuple[str, ...]) -> Mapping[str, tuple[int, int | None]]:
        """Read without locking a row, so no balance is locked before the routes are made to wait."""
        statement = select(BalanceRow).where(col(BalanceRow.app) == self._receiver, col(BalanceRow.name).in_(balances))
        now, found = self._now * MICRO, {}
        for held in self._session.exec(statement):
            refill = Refill(held.mode, held.refill_amount, held.refill_per)
            found[held.name] = _shared(held.amount, held.capacity, refill, held.at, now)
        return found

    def wait_routes(self, jobs: tuple[str, ...], events: tuple[tuple[str, str], ...], until: int, passed: tuple[str, ...] = ()) -> None:
        """One statement. Rows another transaction holds are passed over, so the wait never waits on a lock; those are
        being changed."""
        routes = [and_(col(D.kind) == JOB, col(D.name).in_(jobs))] if jobs else []
        routes += [and_(col(D.kind) == EVENT, col(D.sender) == sender, col(D.name) == name) for sender, name in events]
        if not routes:
            return
        due = (
            col(D.receiver) == self._receiver,
            col(D.status) == PENDING,
            col(D.due_at) <= self._now,
            col(D.id).not_in(passed),
            or_(*routes),
        )
        self._session.exec(update(D).where(_free(D, *due), *due).values(due_at=until).execution_options(synchronize_session=False))

    def rest(self, until: int) -> None:
        """As `wait_routes`, for every route."""
        due = (col(D.receiver) == self._receiver, col(D.status) == PENDING, col(D.due_at) <= self._now)
        self._session.exec(update(D).where(_free(D, *due), *due).values(due_at=until).execution_options(synchronize_session=False))

    def paced(self, balances: tuple[str, ...]) -> tuple[int | None, ...]:
        """One walk over every balance the claim changes, by app and then by name: what each app is owed by the rows
        this claim made final, and the receiver's paces, one name at a time where the two meet, so no balance is
        locked after one that sorts later. Its delivery rows are all locked by then."""
        owed, self.final = self._queue._owed(self._session, self.final), []
        wanted = Counter(balances)
        found: dict[str, list[int | None]] = {}
        for app in sorted(owed.keys() | {self._receiver}):
            given = owed.get(app, {})
            if app != self._receiver:
                give(self._session, app, dict(sorted(given.items())), self._now * MICRO, skip_missing=True)
                continue
            for name in sorted(given.keys() | wanted.keys()):
                if name in given:
                    give(self._session, app, {name: given[name]}, self._now * MICRO, skip_missing=True)
                found[name] = [self._take_one(name) for _ in range(wanted[name])]
        return tuple(found[name].pop(0) for name in balances)

    def wait(self, id: str, until: int) -> None:
        mine = (col(D.receiver) == self._receiver, col(D.id) == id, col(D.status) == PENDING)
        self._session.exec(update(D).where(*mine).values(due_at=until).execution_options(synchronize_session=False))

    def _take_one(self, name: str) -> int | None:
        """1 from the receiver's balance `name`: 0 when taken or there is none, else the seconds until it holds 1."""
        moved = take(self._session, self._receiver, {name: 1}, self._now * MICRO, skip_missing=True)
        return 0 if moved.ok else moved.retry_after

    def take(self, ids: tuple[str, ...], now: int) -> Mapping[str, int]:
        mine = (col(D.receiver) == self._receiver, col(D.id).in_(ids), col(D.status) == PENDING, col(D.expires_at) > now)
        taken = self._queue._change(
            self._session, mine, dict(status=DELIVERING, attempts=D.attempts + 1, lease_until=now + LEASE, due_at=None)
        )
        return {DeliveryId(row.id): row.attempts for row in taken}


def _in_order(table: type[DeliveryRow] | type[PublicationRow], *conditions):
    """Rows of `table` that meet `conditions`, locked in ID order by the statement that names them, so two statements
    over the same rows never each hold one the other waits for."""
    return col(table.id).in_(select(table.id).where(*conditions).order_by(col(table.id)).with_for_update())


def _shared(amount: int, capacity: int, refill: Refill, at: int, now: int) -> tuple[int, int | None]:
    """The whole credits a balance holds at `now` (none below 0), and the seconds until it would hold 1 again once
    those are spent, None when it never would by itself."""
    held, clock = refilled(amount, capacity, refill, at, now)
    whole = max(held, 0)
    return whole, wait_for(held - whole, 1, capacity, refill, clock, now) if capacity >= 1 else None


def _free(table: type[DeliveryRow], *conditions):
    """As `_in_order`, passing over the rows another transaction holds, so the statement never waits for a lock."""
    return col(table.id).in_(select(table.id).where(*conditions).order_by(col(table.id)).with_for_update(skip_locked=True))


def _added(spent: list[tuple[str, dict]]) -> dict[str, dict[str, int]]:
    """What each app spent, added up by balance."""
    owed: dict[str, dict[str, int]] = {}
    for app, amounts in spent:
        for name, amount in amounts.items():
            owed.setdefault(app, {})[name] = owed.get(app, {}).get(name, 0) + amount
    return owed


def _final(status: str, now: int) -> dict:
    """The values that make a row final: no retry time, no lease and no payload, and when it became final."""
    return dict(status=status, due_at=None, lease_until=None, payload=None, finished_at=now)
