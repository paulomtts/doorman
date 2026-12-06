from typing import Protocol

from app.modules.relay.domain.delivery import Record
from app.modules.relay.domain.values import PublicationId


class Outcomes(Protocol):
    def record(self, delivery: Record) -> None:
        """Writes one line for a delivery that reached a final status, for its sender and its receiver, naming both
        (so a publisher's line names the subscriber its copy went to); never its payload. A line that cannot be
        written is lost, and the delivery is not affected. Never raises, and waits a couple of seconds at most."""
        ...

    def records(self, deliveries: tuple[Record, ...]) -> None:
        """Writes the line `record` writes for each of these deliveries, in as few short calls as their number allows
        (one for up to 500): an app's cancel, a claim and the sweep wait on it. Lines that cannot be written are lost,
        and the deliveries are not affected. Never raises."""
        ...

    def skipped(self, publication: PublicationId, publisher: str, subscribers: tuple[str, ...], event: str) -> None:
        """Writes, in one short call, one line for each subscriber left out of a publish because its queue was full,
        each for the publisher and for that subscriber and naming both; never the payload. Lines that cannot be
        written are lost, and the publish is not affected."""
        ...
