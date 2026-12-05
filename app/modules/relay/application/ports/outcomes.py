from typing import Protocol

from app.modules.relay.domain.delivery import Record
from app.modules.relay.domain.values import PublicationId


class Outcomes(Protocol):
    def record(self, delivery: Record) -> None:
        """Writes one line for a delivery that reached a final status, for its sender and its receiver; never its
        payload. A line that cannot be written is lost, and the delivery is not affected."""
        ...

    def cancelled(self, deliveries: tuple[Record, ...]) -> None:
        """Writes, in one short call, the line `record` writes for each delivery an app cancelled: the app's request
        waits on it. Lines that cannot be written are lost, and the deliveries stay cancelled."""
        ...

    def skipped(self, publication: PublicationId, publisher: str, subscribers: tuple[str, ...], event: str) -> None:
        """Writes, in one short call, one line for each subscriber left out of a publish because its queue was full,
        each for the publisher and for that subscriber; never the payload. Lines that cannot be written are lost, and
        the publish is not affected."""
        ...
