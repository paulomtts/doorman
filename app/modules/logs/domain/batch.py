import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from app.modules.logs.domain.errors import BatchInvalid

NS = 1_000_000_000
OLDEST, NEWEST = 60 * 60 * NS, 5 * 60 * NS
"""How far a line's date may be from now. Loki takes nothing older than an hour into a stream it has seen newer lines in."""
MOST_BYTES = 2 * 1024 * 1024
"""A batch, unpacked. Alloy sends at most 1 MiB of lines at a time unless told otherwise."""
MOST_STREAMS, MOST_ENTRIES = 1_000, 50_000
"""A batch's streams and lines, counted as it is read. Alloy's 1 MiB of lines fills 50,000 lines only when they average
under 21 bytes."""
LONGEST_LINE = 256_000
MOST_DATA_A_MINUTE = 60 * 1024 * 1024
"""Bytes one app may store a minute, counted as Loki counts them against its own limit: each line and the labels kept
beside it. Loki's limit for the whole machine is 16 MiB a second."""
KEPT_LABELS = ("service", "container")
LABEL_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


@dataclass(frozen=True)
class Entry:
    at: int
    """Nanoseconds since the epoch, as the sender dated the line."""
    line: str

    def check(self, now: int) -> None:
        """Refuses a line dated out of bounds or too long; checked as each line is read, so a bad batch stops at it."""
        if not now - OLDEST <= self.at <= now + NEWEST:
            raise BatchInvalid("A line is dated more than an hour ago or more than five minutes ahead.")
        if len(self.line.encode()) > LONGEST_LINE:
            raise BatchInvalid(f"A line is longer than {LONGEST_LINE} bytes.")


@dataclass(frozen=True)
class Stream:
    labels: Mapping[str, str]
    """As the sender named them: nothing in them is trusted."""
    entries: tuple[Entry, ...]


@dataclass(frozen=True)
class Record:
    at: int
    line: str
    details: Mapping[str, str]
    """Kept beside the line, never as a label: they cannot pass for another source, and many values cost no index."""

    @property
    def size(self) -> int:
        """Bytes stored: the line and the labels kept beside it."""
        return len(self.line.encode()) + sum(len(name.encode()) + len(value.encode()) for name, value in self.details.items())


@dataclass(frozen=True)
class Batch:
    streams: tuple[Stream, ...]

    def records(self, now: int) -> tuple[Record, ...]:
        """What is stored of the batch: each line with its service and container; every other label is dropped, the
        app's own name among them, since the server names the app. A line dated out of bounds, a line too long or a
        kept label that is not a plain name refuses the whole batch."""
        return tuple(record for stream in self.streams for record in _records(stream, now))


def _records(stream: Stream, now: int) -> Iterator[Record]:
    details = {name: stream.labels[name] for name in KEPT_LABELS if name in stream.labels}
    if not all(LABEL_VALUE.fullmatch(value) for value in details.values()):
        raise BatchInvalid("A service or container label is not a plain name of up to 128 letters, digits, '.', '_' or '-'.")
    for entry in stream.entries:
        entry.check(now)
        yield Record(entry.at, entry.line, details)
