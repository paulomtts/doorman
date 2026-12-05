"""Loki's push protocol, as Alloy's `loki.write` sends it and doorman's `POST /logs` reads it: a protobuf `PushRequest`
(https://github.com/grafana/loki/blob/main/pkg/push/push.proto) in a snappy block
(https://github.com/google/snappy/blob/main/format_description.txt). Written by hand: no dependency is needed."""

from collections.abc import Iterable, Mapping

from doorman_client.logs import LogLine

LENGTH, NUMBER = 2, 0


def _varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _field(number: int, payload: bytes) -> bytes:
    return _varint(number << 3 | LENGTH) + _varint(len(payload)) + payload


def _number(number: int, value: int) -> bytes:
    return _varint(number << 3 | NUMBER) + _varint(value) if value else b""


def labels_text(labels: Mapping[str, str]) -> str:
    """Labels as Prometheus writes them: `{service="web", container="web-1"}`."""
    escaped = {name: value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") for name, value in labels.items()}
    return "{" + ", ".join(f'{name}="{value}"' for name, value in escaped.items()) + "}"


def entry(line: LogLine) -> bytes:
    """An `EntryAdapter`: its `Timestamp` and its text."""
    seconds, nanos = divmod(line.nanoseconds, 1_000_000_000)
    return _field(1, _number(1, seconds) + _number(2, nanos)) + _field(2, line.text.encode())


def push_request(lines: Iterable[LogLine], labels: Mapping[str, str]) -> bytes:
    """A `PushRequest` of one stream: these labels and these lines."""
    return _field(1, _field(1, labels_text(labels).encode()) + b"".join(_field(2, entry(line)) for line in lines))


def snappy(data: bytes) -> bytes:
    """A valid snappy block that stores `data` as one literal: no compression, which Loki's push protocol allows and
    doorman's own limits do not mind, since a batch is kept under a mebibyte."""
    if not data:
        return _varint(0)
    length = len(data) - 1
    if length < 60:
        tag = bytes([length << 2])
    else:
        width = max(1, (length.bit_length() + 7) // 8)
        tag = bytes([(59 + width) << 2]) + length.to_bytes(width, "little")
    return _varint(len(data)) + tag + data
