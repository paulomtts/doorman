from typing import Protocol

from app.modules.relay.domain.delivery import Record


class Outcomes(Protocol):
    def record(self, delivery: Record) -> None:
        """Writes one line for a delivery that reached a final status, for its sender and its receiver; never its
        payload. A line that cannot be written is lost, and the delivery is not affected."""
        ...
