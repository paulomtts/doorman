import json
import logging
import time

from app.kernel.errors import Unavailable
from app.modules.relay.domain.delivery import Record
from app.modules.relay.domain.values import PublicationId
from app.platform.loki import Loki, LokiRefused

logger = logging.getLogger(__name__)


class LokiOutcomes:
    """A delivery's final status as one line in its sender's log stream and one in its receiver's, and a subscriber
    left out of a publish as one in the publisher's and one in the subscriber's; one when they are the same app. Never
    a payload. A line Loki does not take is lost."""

    def __init__(self, loki: Loki):
        self._loki = loki

    def record(self, delivery: Record) -> None:
        line = json.dumps(
            {
                "id": delivery.id,
                "kind": delivery.kind,
                "name": delivery.name,
                "sender": delivery.sender,
                "receiver": delivery.receiver,
                "status": delivery.status,
                "attempts": delivery.attempts,
                "http_status": delivery.http_status,
            }
        )
        self._push(line, delivery.sender, delivery.receiver, "The line for a delivery's final status was lost: Loki did not take it.")

    def skipped(self, publication: PublicationId, publisher: str, subscriber: str, event: str) -> None:
        line = json.dumps(
            {
                "publication": publication,
                "event": event,
                "publisher": publisher,
                "subscriber": subscriber,
                "status": "skipped",
                "reason": "queue full",
            }
        )
        self._push(line, publisher, subscriber, "The line for a subscriber left out of a publish was lost: Loki did not take it.")

    def _push(self, line: str, one: str, other: str, lost: str) -> None:
        """The line in each app's stream, stamped now; `lost` is logged, and nothing raised, when Loki does not take it."""
        at = str(time.time_ns())
        streams = [{"stream": {"app": app}, "values": [[at, line]]} for app in dict.fromkeys((one, other))]
        try:
            self._loki.push(streams)
        except Unavailable, LokiRefused:
            logger.warning(lost)
