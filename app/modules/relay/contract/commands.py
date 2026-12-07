from collections.abc import Mapping
from dataclasses import dataclass, field

from app.modules.relay.contract.views import Attempt


@dataclass(frozen=True)
class SendJobs:
    app: str
    """The sending app, as its token names it."""
    to: tuple[str, ...]
    """The apps to send to; one job each, an app named twice gets one."""
    name: str
    payload: str = field(repr=False)
    """The JSON text of any JSON value; never shown."""
    max_wait: int | None = None
    """Seconds the job may wait to be delivered; 7 days when None."""
    spend: Mapping[str, int] = field(default_factory=dict)
    """Credits to take from the sender's balances, by name, for each job."""
    key: str | None = None
    """The same key again within a day returns the first answer and queues nothing more."""
    issued_at: int = 0
    """When the sender's token was issued, in epoch seconds."""


@dataclass(frozen=True)
class PublishEvent:
    app: str
    """The publishing app, as its token names it."""
    event: str
    """One of the events the app's definition publishes."""
    payload: str = field(repr=False)
    """The JSON text of any JSON value; never shown."""
    max_wait: int | None = None
    """Seconds each copy may wait to be delivered; 7 days when None."""
    spend: Mapping[str, int] = field(default_factory=dict)
    """Credits to take from the publisher's balances, by name, once for the publish."""
    key: str | None = None
    """The same key again within a day returns the first answer and queues nothing more."""
    issued_at: int = 0
    """When the publisher's token was issued, in epoch seconds."""


@dataclass(frozen=True)
class Subscribe:
    app: str
    """The subscribing app, as its token names it."""
    events: tuple[str, ...]
    """Each written `<publisher>.<event>`; one named twice is subscribed once."""
    endpoint: str
    """The name of one of the app's own endpoints, where the copies go."""
    issued_at: int = 0


@dataclass(frozen=True)
class Unsubscribe:
    app: str
    events: tuple[str, ...]
    """Each written `<publisher>.<event>`."""
    issued_at: int = 0


@dataclass(frozen=True)
class ListSubscriptions:
    app: str


@dataclass(frozen=True)
class ReadDeliveries:
    app: str
    ids: tuple[str, ...]


@dataclass(frozen=True)
class ListDeliveries:
    app: str
    status: str | None = None
    publication: str | None = None
    after: str | None = None
    """The last ID of the page before, to list the next one."""


@dataclass(frozen=True)
class CancelDeliveries:
    app: str
    ids: tuple[str, ...]


@dataclass(frozen=True)
class ClaimDeliveries:
    room: int
    """The most attempts to claim: the dispatcher's free threads."""


@dataclass(frozen=True)
class DeliverAttempt:
    attempt: Attempt


@dataclass(frozen=True)
class SweepQueue:
    pass
