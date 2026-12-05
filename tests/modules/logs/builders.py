from datetime import UTC, datetime

from app.modules.logs.domain.batch import NS, Batch, Entry, Record, Stream
from app.modules.logs.domain.sender import Sender

NOW = datetime(2026, 1, 1, tzinfo=UTC)
NOW_NS = int(NOW.timestamp()) * NS
MINUTE = 60 * NS


def a_batch(*lines, labels=None, at=NOW_NS):
    labels = {"service": "api"} if labels is None else labels
    return Batch((Stream(labels, tuple(Entry(at, line) for line in lines or ("started",))),))


def a_record(line="started", at=NOW_NS, details=None):
    return Record(at, line, {"service": "api"} if details is None else details)


def a_sender(disabled=False, cut_off=None):
    return Sender(disabled, cut_off)
