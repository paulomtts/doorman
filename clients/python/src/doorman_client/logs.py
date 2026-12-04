import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime

current_user: ContextVar[str | None] = ContextVar("doorman_user", default=None)


class JsonFormatter(logging.Formatter):
    """One JSON object per line, with the app's name and the verified user. It writes nothing anywhere by itself."""

    def __init__(self, app: str):
        super().__init__()
        self._app = app

    def format(self, record: logging.LogRecord) -> str:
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
