import json
import logging
import time

from app.kernel.errors import Unavailable
from app.modules.relay.domain.delivery import Record
from app.platform.loki import Loki, LokiRefused

logger = logging.getLogger(__name__)


class LokiOutcomes:
    """A delivery's final status as one line in its sender's log stream and one in its receiver's; one when they are the
    same app. Never its payload. A line Loki does not take is lost."""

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
        at = str(time.time_ns())
        streams = [{"stream": {"app": app}, "values": [[at, line]]} for app in dict.fromkeys((delivery.sender, delivery.receiver))]
        try:
            self._loki.push(streams)
        except Unavailable, LokiRefused:
            logger.warning("The line for a delivery's final status was lost: Loki did not take it.")
