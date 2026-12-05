import json
import logging
import time
from collections.abc import Iterable

from app.kernel.errors import Unavailable
from app.modules.relay.domain.delivery import Record
from app.modules.relay.domain.values import PublicationId
from app.platform.loki import Loki, LokiRefused

logger = logging.getLogger(__name__)
REQUEST_WAIT = 2.0
"""Seconds a push made inside an app's request (a publish's skips, a cancel's lines) may wait at each step."""


class LokiOutcomes:
    """A delivery's final status as one line in its sender's log stream and one in its receiver's, and a subscriber
    left out of a publish as one in the publisher's and one in the subscriber's; one when they are the same app. Never
    a payload. A line Loki does not take is lost."""

    def __init__(self, loki: Loki):
        self._loki = loki

    def record(self, delivery: Record) -> None:
        self._push(_streams([delivery]), "The line for a delivery's final status was lost: Loki did not take it.")

    def cancelled(self, deliveries: tuple[Record, ...]) -> None:
        """One push for the whole cancel, waiting at most `REQUEST_WAIT`: it is made in the cancelling app's request."""
        self._push(_streams(deliveries), "The lines for cancelled deliveries were lost: Loki did not take them.", REQUEST_WAIT)

    def skipped(self, publication: PublicationId, publisher: str, subscribers: tuple[str, ...], event: str) -> None:
        """One push for the whole publish, waiting at most `REQUEST_WAIT`: it is made in the publisher's request."""
        streams: dict[str, list[list[str]]] = {}
        at = str(time.time_ns())
        for subscriber in subscribers:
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
            for app in dict.fromkeys((publisher, subscriber)):
                streams.setdefault(app, []).append([at, line])
        lost = "The lines for subscribers left out of a publish were lost: Loki did not take them."
        self._push([{"stream": {"app": app}, "values": values} for app, values in streams.items()], lost, REQUEST_WAIT)

    def _push(self, streams: list[dict], lost: str, timeout: float | None = None) -> None:
        """`lost` is logged, and nothing raised, when Loki does not take the streams."""
        try:
            if timeout is None:
                self._loki.push(streams)
            else:
                self._loki.push(streams, timeout=timeout)
        except Unavailable, LokiRefused:
            logger.warning(lost)


def _streams(deliveries: Iterable[Record]) -> list[dict]:
    """Each delivery's line in its sender's stream and in its receiver's, once when they are the same app."""
    streams: dict[str, list[list[str]]] = {}
    at = str(time.time_ns())
    for delivery in deliveries:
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
        for app in dict.fromkeys((delivery.sender, delivery.receiver)):
            streams.setdefault(app, []).append([at, line])
    return [{"stream": {"app": app}, "values": values} for app, values in streams.items()]
