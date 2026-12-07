from dataclasses import dataclass, field

from app.modules.relay.domain.values import DeliveryId, PublicationId


@dataclass(frozen=True)
class DeliveryView:
    """A delivery as its sender sees it."""

    id: DeliveryId
    kind: str
    """`job`, or `event` for an event's copy."""
    to: str
    """The receiver; for an event's copy, the subscriber it went to, which its publisher may see."""
    name: str
    status: str
    attempts: int
    http_status: int | None
    """The status the last attempt was answered with; None before any, or when none came back."""
    publication: PublicationId | None


@dataclass(frozen=True)
class Attempt:
    """One attempt a dispatcher claimed: what it posts, where, and the attempt's number. The URL, the token and the
    body are never shown."""

    id: DeliveryId
    receiver: str
    number: int
    """1 for the first attempt; the result is written only while the delivery is still on this attempt."""
    url: str = field(repr=False)
    token: str = field(repr=False)
    """The callback token whose audience is the receiver."""
    body: str = field(repr=False)
    """The JSON text posted: the delivery's ID, kind, sender, name, payload and attempt number."""
    lease_until: int
    """When the attempt's lease ends, in epoch seconds: one not yet made 15 seconds before then is not made."""
    kind: str
    """`job`, or `event` for an event's copy."""
    sender: str
    name: str
    """The delivery's kind, its sender and the job's or the event's name: what is read again just before the post, to
    see that the delivery is still allowed and still goes to `url`."""


@dataclass(frozen=True)
class SubscriptionView:
    """A subscription as its subscriber sees it."""

    event: str
    """Written `<publisher>.<event>`."""
    endpoint: str
