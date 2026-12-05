from sqlmodel import col, delete, select, update

from app.kernel.errors import Unavailable
from app.modules.relay.domain.delivery import MOST_SUBSCRIPTIONS, Subscription
from app.modules.relay.domain.errors import TooManySubscriptions
from app.platform.sql import Engine, Session
from app.platform.sql.locks import xact_lock
from app.platform.sql.tables.relay import SubscriptionRow
from app.platform.sql.transaction import transaction, written

S = SubscriptionRow


class DbSubscriptions:
    """Subscriptions as rows of `subscriptions`. A subscriber's rows change only under its `subscriptions:<name>` lock,
    so its count is exact and a row is never moved and removed at once."""

    def __init__(self, engine: Engine):
        self._engine = engine

    def put(self, subscriber: str, events: tuple[tuple[str, str], ...], endpoint: str) -> None:
        """Tried again once when a row it found missing was written by another request first, which only a request
        that does not take the lock can do."""
        for _ in range(2):
            with transaction(self._engine) as session:
                if self._put(session, subscriber, events, endpoint):
                    return
        raise Unavailable("The subscriptions could not be written.")

    def remove(self, subscriber: str, publisher: str, event: str) -> None:
        with transaction(self._engine) as session:
            xact_lock(session, _lock(subscriber))
            session.exec(delete(S).where(*_one(subscriber, publisher, event)))

    def of(self, subscriber: str) -> tuple[Subscription, ...]:
        statement = select(S).where(col(S.subscriber) == subscriber).order_by(col(S.publisher), col(S.event))
        with transaction(self._engine) as session:
            return tuple(_subscription(row) for row in session.exec(statement))

    def to(self, publisher: str, event: str) -> tuple[Subscription, ...]:
        statement = select(S).where(col(S.publisher) == publisher, col(S.event) == event).order_by(col(S.subscriber))
        with transaction(self._engine) as session:
            return tuple(_subscription(row) for row in session.exec(statement))

    def get(self, subscriber: str, publisher: str, event: str) -> Subscription | None:
        with transaction(self._engine) as session:
            row = session.exec(select(S).where(*_one(subscriber, publisher, event))).first()
            return None if row is None else _subscription(row)

    def _put(self, session: Session, subscriber: str, events: tuple[tuple[str, str], ...], endpoint: str) -> bool:
        """False, rolled back, when an insert met a row another request wrote first."""
        xact_lock(session, _lock(subscriber))
        held = self._held(session, subscriber)
        named = tuple(dict.fromkeys(events))
        new = [pair for pair in named if pair not in held]
        if len(held) + len(new) > MOST_SUBSCRIPTIONS:
            raise TooManySubscriptions()
        for publisher, event in named:
            if held.get((publisher, event)) not in (None, endpoint):
                session.exec(update(S).where(*_one(subscriber, publisher, event)).values(endpoint=endpoint))
        return written(session, [S(subscriber=subscriber, publisher=publisher, event=event, endpoint=endpoint) for publisher, event in new])

    def _held(self, session: Session, subscriber: str) -> dict[tuple[str, str], str]:
        """The subscriber's subscriptions, each `(publisher, event)` with its endpoint."""
        rows = session.exec(select(S.publisher, S.event, S.endpoint).where(col(S.subscriber) == subscriber)).all()
        return {(publisher, event): endpoint for publisher, event, endpoint in rows}


def _lock(subscriber: str) -> str:
    """No app's own lock, which is its bare name and holds no colon."""
    return f"subscriptions:{subscriber}"


def _one(subscriber: str, publisher: str, event: str) -> tuple:
    return col(S.subscriber) == subscriber, col(S.publisher) == publisher, col(S.event) == event


def _subscription(row: SubscriptionRow) -> Subscription:
    return Subscription(row.publisher, row.event, row.subscriber, row.endpoint)
