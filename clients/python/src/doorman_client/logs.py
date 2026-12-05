"""Log lines: JSON formatting for `logging`, and the lines `Logs.send` takes."""

import json
import logging
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime

current_user: ContextVar[str | None] = ContextVar("doorman_user", default=None)
"""The person `Doorman.verify` last accepted in this context, for `JsonFormatter`."""


@dataclass(frozen=True)
class LogLine:
    """One line for `Logs.send`, dated `at` (an aware `datetime`; now when left out). doorman takes lines from up to
    an hour ago to five minutes ahead, of up to 256,000 bytes each."""

    text: str
    at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise ValueError("A log line's time needs a time zone, for example datetime.now(UTC).")

    @property
    def nanoseconds(self) -> int:
        """Since the epoch, as Loki dates lines."""
        delta = self.at - datetime(1970, 1, 1, tzinfo=UTC)
        return (delta.days * 86_400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1000


class JsonFormatter(logging.Formatter):
    """One JSON object per line, with the app's name and the verified user. It writes nothing anywhere by itself."""

    def __init__(self, app: str):
        """`app` is written on every line as `"app"`."""
        super().__init__()
        self._app = app

    def format(self, record: logging.LogRecord) -> str:
        """The record as one JSON object, with `user_id` when a person was verified in this context."""
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "app": self._app,
            "message": record.getMessage(),
        }
        if user := current_user.get():
            line["user_id"] = user
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False)
