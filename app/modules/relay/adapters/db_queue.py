from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from sqlmodel import and_, case, col, delete, exists, func, or_, select, union_all, update

from app.kernel.errors import Unavailable
from app.modules.relay.application.ports.queue import Accepted, Publication
from app.modules.relay.domain.delivery import (
    CANCELLED,
    DELIVERING,
    EVENT,
    EXPIRED,
    FAILED,
    LEASE,
    MOST_A_PAGE,
    MOST_ATTEMPTS,
    MOST_FROM_ONE,
    MOST_IN_FLIGHT,
    MOST_WAITING,
    PENDING,
    Record,
    Waiting,
)
from app.modules.relay.domain.errors import QueueFull
from app.modules.relay.domain.values import DeliveryId, PublicationId
from app.platform.sql import Engine, Session
from app.platform.sql.balances import KEPT_FOR, forget_keys
from app.platform.sql.locks import holding, try_xact_lock, xact_lock
from app.platform.sql.tables.apps import AppRow
from app.platform.sql.tables.relay import DeliveryRow, PublicationRow
from app.platform.sql.transaction import transaction, written

DAY = 24 * 60 * 60
PAYLOAD_KEPT, RECORD_KEPT = 3 * DAY, 30 * DAY
"""Seconds after a final status that a delivery keeps its payload, and its record."""
SWEEP = "relay:sweep"
"""The sweep's lock. An app's own lock is its bare name, which never holds a colon."""
D = DeliveryRow
P = PublicationRow


class DbQueue:
    """Deliveries as rows of `deliveries`. Every change of status is one conditional statement that returns what it
    changed; rows changed many at a time are locked in ID order first, so two such statements never wait on each other
    in turn. Locks: a send takes its key's lock, then each receiver's `queue:` lock in name order; a claim takes its
    receiver's `claim:` lock without waiting; the sweep `relay:sweep`, on a connection of its own."""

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
                accepted = self._accept(session, jobs, key, now)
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
                published = self._publish(session, publication, publisher, event, copies, key, now)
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
            changed = self._change(session, (col(D.sender) == sender, col(D.id).in_(ids), col(D.status) == PENDING), _final(CANCELLED, now))
        by_id = {record.id: record for record in changed}
        return tuple(by_id[id] for id in dict.fromkeys(ids) if id in by_id)

    def due(self, now: int, limit: int) -> tuple[str, ...]:
        """One query: receivers with a lapsed lease, and those with a delivery due that are not disabled (a receiver
        with no app row is not) and not already at `MOST_IN_FLIGHT` live leases, each by its oldest such row."""
        lapsed = (
            select(col(D.receiver), func.min(D.accepted_at).label("oldest"))
            .where(col(D.status) == DELIVERING, col(D.lease_until) <= now)
            .group_by(col(D.receiver))
        )
        busy = (
            select(col(D.receiver))
            .where(col(D.status) == DELIVERING, col(D.lease_until) > now)
            .group_by(col(D.receiver))
            .having(func.count() >= MOST_IN_FLIGHT)
            .subquery()
        )
        waiting = (
            select(col(D.receiver), func.min(D.accepted_at).label("oldest"))
            .outerjoin(AppRow, col(AppRow.id) == col(D.receiver))
            .where(
                col(D.status) == PENDING,
                col(D.due_at) <= now,
                col(D.expires_at) > now,
                or_(col(AppRow.disabled).is_(None), col(AppRow.disabled).is_(False)),
                col(D.receiver).not_in(select(busy.c.receiver)),
            )
            .group_by(col(D.receiver))
        )
        either = union_all(lapsed, waiting).subquery()
        statement = (
            select(either.c.receiver).group_by(either.c.receiver).order_by(func.min(either.c.oldest), either.c.receiver).limit(limit)
        )
        with transaction(self._engine) as session:
            return tuple(session.exec(statement).all())

    @contextmanager
    def claiming(self, receiver: str, now: int) -> Iterator["DbClaiming | None"]:
        with transaction(self._engine) as session:
            if not try_xact_lock(session, f"claim:{receiver}"):
                yield None
                return
            yield DbClaiming(self, session, receiver, now)

    def finish(self, id: str, attempts: int, status: str, http_status: int | None, due_at: int | None, now: int) -> Record | None:
        statement = (
            update(D)
            .where(col(D.id) == id, col(D.status) == DELIVERING, col(D.attempts) == attempts)
            .values(status=status, http_status=http_status, due_at=due_at, lease_until=None, finished_at=None if status == PENDING else now)
        )
        with transaction(self._engine) as session:
            changed = self._returned(session, statement)
        return changed[0] if changed else None

    @contextmanager
    def sweeping(self) -> Iterator[bool]:
        with holding(self._engine, SWEEP) as mine:
            yield mine

    def expire(self, now: int) -> tuple[Record, ...]:
        with transaction(self._engine) as session:
            return self._change(session, (col(D.status) == PENDING, col(D.expires_at) <= now), _final(EXPIRED, now))

    def routes(self) -> tuple[tuple[str, str, str, str], ...]:
        route = (col(D.kind), col(D.sender), col(D.receiver), col(D.name))
        with transaction(self._engine) as session:
            found = session.exec(select(*route).where(col(D.status) == PENDING).distinct().order_by(*route)).all()
        return tuple((kind, sender, receiver, name) for kind, sender, receiver, name in found)

    def cancel_route(self, kind: str, sender: str, receiver: str, name: str, now: int) -> tuple[Record, ...]:
        route = (col(D.kind) == kind, col(D.sender) == sender, col(D.receiver) == receiver, col(D.name) == name)
        with transaction(self._engine) as session:
            return self._change(session, (*route, col(D.status) == PENDING), _final(CANCELLED, now))

    def forget(self, now: int) -> None:
        with transaction(self._engine) as session:
            session.exec(update(D).where(col(D.finished_at) <= now - PAYLOAD_KEPT, col(D.payload).is_not(None)).values(payload=None))
            session.exec(delete(D).where(col(D.finished_at) <= now - RECORD_KEPT))
            copies_left = exists().where(col(D.publication_id) == col(P.id))
            session.exec(delete(P).where(col(P.accepted_at) <= now - RECORD_KEPT, ~copies_left))
            session.exec(update(D).where(col(D.key).is_not(None), col(D.accepted_at) <= now - KEPT_FOR).values(key=None))
            session.exec(update(P).where(col(P.key).is_not(None), col(P.accepted_at) <= now - KEPT_FOR).values(key=None))
            forget_keys(session, now - KEPT_FOR + 1)

    def _accept(self, session: Session, jobs: tuple[Waiting, ...], key: str | None, now: int) -> Accepted | None:
        """None when another send under the key wrote first and its answer could not be read back."""
        sender, receivers = jobs[0].sender, sorted({job.receiver for job in jobs})
        if key is not None:
            xact_lock(session, f"send:{sender}:{key}")
        for receiver in receivers:
            xact_lock(session, f"queue:{receiver}")
        if key is not None:
            if (answer := self._answered(session, sender, key, now)) is not None:
                return answer
            held = and_(col(D.sender) == sender, col(D.key) == key, col(D.accepted_at) <= now - KEPT_FOR)
            session.exec(update(D).where(held).values(key=None))
        if self._full(session, sender, receivers):
            raise QueueFull()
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
            )
            for job in jobs
        ]
        if written(session, rows):
            return Accepted({job.receiver: job.id for job in jobs}, {})
        return None if key is None else self._answered(session, sender, key, now)

    def _publish(
        self,
        session: Session,
        publication: PublicationId,
        publisher: str,
        event: str,
        copies: tuple[Waiting, ...],
        key: str | None,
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
            held = and_(col(P.publisher) == publisher, col(P.key) == key, col(P.accepted_at) <= now - KEPT_FOR)
            session.exec(update(P).where(held).values(key=None))
        full = self._full(session, publisher, sorted({copy.receiver for copy in copies}))
        made = [copy for copy in copies if copy.receiver not in full]
        skipped = [copy.receiver for copy in copies if copy.receiver in full]
        row = P(id=publication, publisher=publisher, event=event, key=key, copies=len(made), skipped=skipped, accepted_at=now)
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
            return Publication(publication, len(made), tuple(skipped), {})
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

    def _change(self, session: Session, conditions: tuple, values: dict) -> tuple[Record, ...]:
        """Locks the rows that meet `conditions` in ID order, then changes those that still meet them."""
        locked = select(D.id).where(*conditions).order_by(col(D.id)).with_for_update()
        return self._returned(session, update(D).where(col(D.id).in_(locked), *conditions).values(**values))

    def _returned(self, session: Session, statement) -> tuple[Record, ...]:
        rows = session.exec(statement.returning(D).execution_options(synchronize_session=False)).scalars().all()
        return tuple(self._record(row) for row in sorted(rows, key=lambda row: (row.accepted_at, row.id)))

    def _record(self, row: DeliveryRow) -> Record:
        publication = None if row.publication_id is None else PublicationId(row.publication_id)
        return Record(
            DeliveryId(row.id), row.kind, row.sender, row.receiver, row.name, row.status, row.attempts, row.http_status, publication
        )


class DbClaiming:
    """One receiver's rows inside a claim's transaction, which holds `claim:<receiver>`."""

    def __init__(self, queue: DbQueue, session: Session, receiver: str, now: int):
        self._queue, self._session, self._receiver, self._now = queue, session, receiver, now

    def put_back(self) -> tuple[Record, ...]:
        lapsed = (col(D.receiver) == self._receiver, col(D.status) == DELIVERING, col(D.lease_until) <= self._now)
        failed = self._queue._change(self._session, (*lapsed, col(D.attempts) >= MOST_ATTEMPTS), _final(FAILED, self._now))
        self._queue._change(self._session, lapsed, dict(status=PENDING, due_at=self._now, lease_until=None))
        return failed

    def in_flight(self) -> int:
        statement = select(func.count()).select_from(D).where(col(D.receiver) == self._receiver, col(D.status) == DELIVERING)
        return self._session.exec(statement).one()

    def candidates(self, limit: int) -> tuple[Waiting, ...]:
        statement = (
            select(D)
            .where(col(D.receiver) == self._receiver, col(D.status) == PENDING, col(D.due_at) <= self._now, col(D.expires_at) > self._now)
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
        return self._queue._change(self._session, mine, _final(CANCELLED, self._now))

    def paced(self, balance: str) -> int | None:
        raise NotImplementedError("Pacing is built in Task 16.")

    def wait(self, id: str, until: int) -> None:
        raise NotImplementedError("Pacing is built in Task 16.")

    def take(self, ids: tuple[str, ...], now: int) -> Mapping[str, int]:
        mine = (col(D.receiver) == self._receiver, col(D.id).in_(ids), col(D.status) == PENDING, col(D.expires_at) > now)
        taken = self._queue._change(
            self._session, mine, dict(status=DELIVERING, attempts=D.attempts + 1, lease_until=now + LEASE, due_at=None)
        )
        return {record.id: record.attempts for record in taken}


def _final(status: str, now: int) -> dict:
    """The values that make a row final: no retry time and no lease, and when it became final."""
    return dict(status=status, due_at=None, lease_until=None, finished_at=now)
