"""Loki: reading its push protocol as Alloy's `loki.write` sends it, a snappy block holding a protobuf `PushRequest`
(https://github.com/grafana/loki/blob/main/pkg/push/push.proto), and pushing lines to it."""

import logging
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import httpx

from app.kernel.errors import Unavailable
from app.platform.snappy import SnappyError, SnappyTooLarge, decompress

logger = logging.getLogger(__name__)

LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')
ESCAPES = {"\\\\": "\\", '\\"': '"', "\\n": "\n"}
VARINT, I64, LEN, I32 = 0, 1, 2, 5
MOST_LABELS = 4096
"""A stream's label string, in bytes, refused before it is parsed."""


class PushError(ValueError):
    pass


class PushTooLarge(PushError):
    pass


class LokiRefused(Exception):
    """Loki answered a 4xx other than 429: it will refuse the same lines again, so they are not worth retrying."""


@dataclass(frozen=True)
class PushedEntry:
    at: int
    """Nanoseconds since the epoch."""
    line: str


@dataclass(frozen=True)
class PushedStream:
    labels: dict[str, str]
    entries: list[PushedEntry]


def decode_push(body: bytes, most: int, most_streams: int, most_entries: int, check: Callable[[int, str], None]) -> list[PushedStream]:
    """Every stream with its labels and lines. Structured metadata and anything else the request holds are left out.
    Streams and lines are counted as they are read, and each line is handed to `check` as soon as it is read, so a
    batch that holds too many or a bad one stops there."""
    try:
        request = decompress(body, most)
    except SnappyTooLarge as error:
        raise PushTooLarge(str(error)) from None
    except SnappyError as error:
        raise PushError(str(error)) from None
    streams: list[PushedStream] = []
    lines = 0
    for message in _messages(request, 1):
        if len(streams) == most_streams:
            raise PushTooLarge(f"The batch holds more than {most_streams} streams.")
        labels, entries = "{}", []
        for number, value in _fields(message):
            if number == 1:
                labels = _label_text(_bytes(value))
            elif number == 2:
                lines += 1
                if lines > most_entries:
                    raise PushTooLarge(f"The batch holds more than {most_entries} lines.")
                entries.append(_entry(_bytes(value)))
                check(entries[-1].at, entries[-1].line)
        streams.append(PushedStream(_labels(labels), entries))
    return streams


def _label_text(value: bytes) -> str:
    if len(value) > MOST_LABELS:
        raise PushError(f"A stream's labels are longer than {MOST_LABELS} bytes.")
    return _text(value)


def _entry(message: bytes) -> PushedEntry:
    seconds, nanos = 0, 0
    for timestamp in _messages(message, 1):
        for number, value in _fields(timestamp):
            if number == 1 and isinstance(value, int):
                seconds = value - (1 << 64) if value >= 1 << 63 else value
            elif number == 2 and isinstance(value, int):
                nanos = value
    if not 0 <= nanos < 1_000_000_000:
        raise PushError("A timestamp's nanoseconds are out of range.")
    lines = [_text(value) for value in _messages(message, 2)]
    return PushedEntry(seconds * 1_000_000_000 + nanos, lines[-1] if lines else "")


def _labels(text: str) -> dict[str, str]:
    """Labels written as Prometheus writes them: `{name="value", other="value"}`."""
    if not (text.startswith("{") and text.endswith("}")):
        raise PushError("A stream's labels are not in braces.")
    labels, at, inner = {}, 0, text[1:-1]
    while at < len(inner):
        match = LABEL.match(inner, at)
        if match is None or match[1] in labels:
            raise PushError("A stream's labels cannot be read.")
        labels[match[1]] = re.sub(r"\\.", lambda escape: ESCAPES.get(escape[0], escape[0]), match[2])
        at = match.end()
        if at < len(inner):
            if not inner.startswith(",", at):
                raise PushError("A stream's labels cannot be read.")
            at += 1
            while inner.startswith(" ", at):
                at += 1
    return labels


def _messages(message: bytes, wanted: int) -> Iterator[bytes]:
    for number, value in _fields(message):
        if number == wanted:
            yield _bytes(value)


def _bytes(value: int | bytes | None) -> bytes:
    if not isinstance(value, bytes):
        raise PushError("A field has the wrong type.")
    return value


def _fields(message: bytes) -> Iterator[tuple[int, int | bytes | None]]:
    at = 0
    while at < len(message):
        key, at = _varint(message, at)
        number, kind = key >> 3, key & 7
        if number == 0:
            raise PushError("A field has number zero.")
        if kind == VARINT:
            value, at = _varint(message, at)
            yield number, value
        elif kind == LEN:
            length, at = _varint(message, at)
            if at + length > len(message):
                raise PushError("A field runs past the end of its message.")
            yield number, message[at : at + length]
            at += length
        elif kind in (I64, I32):
            at += 8 if kind == I64 else 4
            if at > len(message):
                raise PushError("A field runs past the end of its message.")
            yield number, None
        else:
            raise PushError("A field has an unknown wire type.")


def _varint(message: bytes, at: int) -> tuple[int, int]:
    value = 0
    for shift in range(0, 70, 7):
        if at >= len(message):
            raise PushError("The message ends early.")
        byte = message[at]
        value |= (byte & 0x7F) << shift
        at += 1
        if not byte & 0x80:
            return value & ((1 << 64) - 1), at
    raise PushError("A varint is too long.")


def _text(value: bytes) -> str:
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        raise PushError("A text field is not UTF-8.") from None


class Loki:
    def __init__(self, http: httpx.Client, base_url: str):
        self._http, self._url = http, f"{base_url}/loki/api/v1/push"

    def push(self, streams: list[dict], timeout: float | None = None) -> None:
        """Streams in Loki's JSON form, waiting at most `timeout` seconds at each step when given, else as the client
        does. Neither the lines nor Loki's answer is logged: Loki repeats lines in its errors."""
        wait = httpx.USE_CLIENT_DEFAULT if timeout is None else httpx.Timeout(timeout)
        try:
            response = self._http.post(self._url, json={"streams": streams}, timeout=wait)
        except httpx.HTTPError as error:
            logger.warning("Loki did not answer a push: %s", type(error).__name__)
            raise Unavailable("Loki did not answer.") from None
        if not response.is_success:
            logger.warning("Loki answered %s to a push.", response.status_code)
            if response.is_client_error and response.status_code != 429:
                raise LokiRefused(f"Loki answered {response.status_code}.")
            raise Unavailable(f"Loki answered {response.status_code}.")
