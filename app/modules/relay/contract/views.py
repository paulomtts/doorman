from dataclasses import dataclass

from app.modules.relay.domain.values import DeliveryId, PublicationId


@dataclass(frozen=True)
class DeliveryView:
    """A delivery as its sender sees it."""

    id: DeliveryId
    kind: str
    """`job`, or `event` for an event's copy."""
    to: str
    """The receiver."""
    name: str
    status: str
    attempts: int
    http_status: int | None
    """The status the last attempt was answered with; None before any, or when none came back."""
    publication: PublicationId | None
