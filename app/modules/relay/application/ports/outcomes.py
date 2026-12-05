from typing import Protocol

from app.modules.relay.domain.delivery import Record
from app.modules.relay.domain.values import PublicationId


class Outcomes(Protocol):
    def record(self, delivery: Record) -> None:
        """Writes one line for a delivery that reached a final status, for its sender and its receiver; never its
        payload. A line that cannot be written is lost, and the delivery is not affected."""
        ...

    def skipped(self, publication: PublicationId, publisher: str, subscriber: str, event: str) -> None:
        """Writes one line for a subscriber left out of a publish because its queue was full, for the publisher and for
        the subscriber; never the payload. A line that cannot be written is lost, and the publish is not affected."""
        ...
