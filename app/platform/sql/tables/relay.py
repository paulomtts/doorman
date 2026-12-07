from sqlalchemy import Index, Integer, Text, UniqueConstraint, text
from sqlmodel import JSON, BigInteger, Column, Field, SQLModel


def _partial(name: str, column: str, where: str) -> Index:
    """An index of the rows that meet `where` only, on Postgres and on SQLite alike."""
    return Index(name, column, postgresql_where=text(where), sqlite_where=text(where))


class DeliveryRow(SQLModel, table=True):
    """One delivery of a job or of an event's copy to one receiver, and its status. Times are epoch seconds. `key` is
    the sender's key for a job, cleared a day after it was accepted; an event's copy carries none."""

    __tablename__ = "deliveries"
    __table_args__ = (
        Index("ix_deliveries_status_due_at", "status", "due_at"),
        Index("ix_deliveries_status_lease_until", "status", "lease_until"),
        Index("ix_deliveries_receiver_status", "receiver", "status"),
        Index("ix_deliveries_sender_id", "sender", "id"),
        Index("ix_deliveries_publication_id", "publication_id"),
        Index("ix_deliveries_finished_at", "finished_at"),
        _partial("ix_deliveries_payload_finished_at", "finished_at", "payload IS NOT NULL"),
        _partial("ix_deliveries_keyed_accepted_at", "accepted_at", "key IS NOT NULL"),
        UniqueConstraint("sender", "key", "receiver", name="uq_deliveries_sender_key_receiver"),
    )
    id: str = Field(primary_key=True)
    kind: str
    sender: str
    receiver: str
    name: str
    publication_id: str | None = None
    payload: str | None = Field(default=None, sa_type=Text)
    """The JSON text sent; removed by the change that makes the status final."""
    status: str
    attempts: int = 0
    http_status: int | None = None
    accepted_at: int = Field(sa_type=BigInteger)
    expires_at: int = Field(sa_type=BigInteger)
    due_at: int | None = Field(default=None, sa_type=BigInteger)
    """When a `pending` row may be taken; None once it is not `pending`."""
    lease_until: int | None = Field(default=None, sa_type=BigInteger)
    finished_at: int | None = Field(default=None, sa_type=BigInteger)
    key: str | None = None
    spent: dict | None = Field(default=None, sa_column=Column(JSON(none_as_null=True)))
    """What was taken from each of the sender's balances; SQL NULL, not JSON `null`, when nothing was."""
    refunded: bool = False


class PublicationRow(SQLModel, table=True):
    """One publish of an event, whose copies are deliveries. `key` is the publisher's key, cleared a day after it was
    accepted; the row is deleted 30 days after it was accepted, once none of its copies is left."""

    __tablename__ = "publications"
    __table_args__ = (
        UniqueConstraint("publisher", "key", name="uq_publications_publisher_key"),
        Index("ix_publications_accepted_at", "accepted_at"),
        _partial("ix_publications_keyed_accepted_at", "accepted_at", "key IS NOT NULL"),
        _partial("ix_publications_open", "id", "NOT refunded AND NOT settled AND spent IS NOT NULL"),
    )
    id: str = Field(primary_key=True)
    publisher: str
    event: str
    key: str | None = None
    copies: int = 0
    skipped: list | None = Field(default=None, sa_column=Column(JSON))
    """The names of the subscribers left out because their queue was full, so a key seen again answers with them.
    The publish's answer gives only how many; the publisher's log names them."""
    spent: dict | None = Field(default=None, sa_column=Column(JSON(none_as_null=True)))
    """What was taken from each of the sender's balances; SQL NULL, not JSON `null`, when nothing was."""
    refunded: bool = False
    settled: bool = False
    """A copy was delivered, so what it spent is never given back and the refund scan passes it over. Internal."""
    accepted_at: int = Field(sa_type=BigInteger)


class SubscriptionRow(SQLModel, table=True):
    """An app's subscription to another app's event, and the endpoint its copies go to."""

    __tablename__ = "subscriptions"
    __table_args__ = (Index("ix_subscriptions_publisher_event", "publisher", "event"),)
    subscriber: str = Field(primary_key=True)
    publisher: str = Field(primary_key=True)
    event: str = Field(primary_key=True)
    endpoint: str


class LineRow(SQLModel, table=True):
    """A log line still to be written about a delivery its sender cancelled, or about a publish that left a subscriber
    out: only which one, never a payload. Written in the transaction that makes the change, and removed by the process
    that takes it to write it. `id` only orders the rows, oldest first."""

    __tablename__ = "outcome_lines"
    id: int | None = Field(
        default=None, sa_column=Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    )
    delivery_id: str | None = None
    publication_id: str | None = None
