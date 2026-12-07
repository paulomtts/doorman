import json
import logging
import time
from collections.abc import Iterable

from app.kernel.errors import Unavailable
from app.modules.relay.domain.delivery import Record, Skip
from app.platform.loki import Loki, LokiRefused

logger = logging.getLogger(__name__)
REQUEST_WAIT = 2.0
"""Seconds a push may wait at each step: it is made on an attempt's thread, inside a claim round or inside the sweep,
none of which may stall on the log server. No request of an app's makes one."""
MOST_A_PUSH = 1000
"""Lines one push holds."""


class LokiOutcomes:
    """A delivery's final status as one line in its sender's log stream and one in its receiver's, and a subscriber
    left out of a publish as one in the publisher's and one in the subscriber's; one when they are the same app. Never
    a payload. A line Loki does not take is lost."""

    def __init__(self, loki: Loki):
        self._loki = loki

    def record(self, delivery: Record) -> None:
        self._push(_streams(_lines([delivery])), "The line for a delivery's final status was lost: Loki did not take it.")

    def records(self, deliveries: tuple[Record, ...]) -> None:
        """Pushes of `MOST_A_PUSH` lines at most, each waiting at most `REQUEST_WAIT`; one Loki does not take is lost
        and the next is still made."""
        self._pushes(_lines(deliveries), "Lines for deliveries' final statuses were lost: Loki did not take them.")

    def skipped(self, skips: tuple[Skip, ...]) -> None:
        """Pushes as `records` makes them: the sweep makes them, for the publishes whose lines it took together."""
        self._pushes(_skip_lines(skips), "The lines for subscribers left out of a publish were lost: Loki did not take them.")

    def _pushes(self, lines: list[tuple[str, str]], lost: str) -> None:
        """The lines in pushes of `MOST_A_PUSH` at most; one Loki does not take is lost and the next is still made."""
        for start in range(0, len(lines), MOST_A_PUSH):
            self._push(_streams(lines[start : start + MOST_A_PUSH]), lost)

    def _push(self, streams: list[dict], lost: str) -> None:
        """Waits at most `REQUEST_WAIT` at each step. `lost` is logged, and nothing raised, when Loki does not take the
        streams, or the push fails in any other way."""
        try:
            self._loki.push(streams, timeout=REQUEST_WAIT)
        except Unavailable, LokiRefused:
            logger.warning(lost)
        except Exception as error:
            logger.warning("%s (%s)", lost, type(error).__name__)


def _lines(deliveries: Iterable[Record]) -> list[tuple[str, str]]:
    """Each delivery's line, as `(app, line)`, for its sender and for its receiver, once when they are the same app."""
    lines = []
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
        lines += [(app, line) for app in dict.fromkeys((delivery.sender, delivery.receiver))]
    return lines


def _skip_lines(skips: Iterable[Skip]) -> list[tuple[str, str]]:
    """Each left-out subscriber's line, as `(app, line)`, for the publisher and for that subscriber, once when they
    are the same app."""
    lines = []
    for skip in skips:
        for subscriber in skip.subscribers:
            line = json.dumps(
                {
                    "publication": skip.publication,
                    "event": skip.event,
                    "publisher": skip.publisher,
                    "subscriber": subscriber,
                    "status": "skipped",
                    "reason": "queue full",
                }
            )
            lines += [(app, line) for app in dict.fromkeys((skip.publisher, subscriber))]
    return lines


def _streams(lines: Iterable[tuple[str, str]]) -> list[dict]:
    """The lines in one stream for each app, in the order first met, all stamped now."""
    streams: dict[str, list[list[str]]] = {}
    at = str(time.time_ns())
    for app, line in lines:
        streams.setdefault(app, []).append([at, line])
    return [{"stream": {"app": app}, "values": values} for app, values in streams.items()]
