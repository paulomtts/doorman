"""Log lines sent as Loki's push protocol: a snappy block holding a protobuf `PushRequest`."""

from datetime import UTC, datetime

import httpx
import pytest

from doorman_client import DoormanError, LogLine
from doorman_client.wire import push_request, snappy


def varint(data: bytes, at: int) -> tuple[int, int]:
    value, shift = 0, 0
    while True:
        byte = data[at]
        value |= (byte & 0x7F) << shift
        at, shift = at + 1, shift + 7
        if not byte & 0x80:
            return value, at


def unsnappy(data: bytes) -> bytes:
    """Snappy's block format, every element kind: https://github.com/google/snappy/blob/main/format_description.txt"""
    size, at = varint(data, 0)
    out = bytearray()
    while at < len(data):
        tag = data[at]
        at += 1
        if tag & 3 == 0:
            length = tag >> 2
            if length >= 60:
                extra = length - 59
                length = int.from_bytes(data[at : at + extra], "little")
                at += extra
            out += data[at : at + length + 1]
            at += length + 1
        else:
            raise AssertionError("only literals are expected")
    assert len(out) == size
    return bytes(out)


def fields(message: bytes) -> list[tuple[int, int | bytes]]:
    found, at = [], 0
    while at < len(message):
        key, at = varint(message, at)
        if key & 7 == 0:
            value, at = varint(message, at)
        else:
            length, at = varint(message, at)
            value, at = message[at : at + length], at + length
        found.append((key >> 3, value))
    return found


def streams(body: bytes) -> list[tuple[str, list[tuple[int, str]]]]:
    decoded = []
    for _, stream in fields(unsnappy(body)):
        labels, entries = "", []
        for number, value in fields(stream):
            if number == 1:
                labels = value.decode()
            else:
                parts = dict(fields(value))
                timestamp = dict(fields(parts[1]))
                entries.append((timestamp.get(1, 0) * 1_000_000_000 + timestamp.get(2, 0), parts[2].decode()))
        decoded.append((labels, entries))
    return decoded


AT = datetime(2026, 12, 4, 10, 0, 0, 123456, tzinfo=UTC)
NS = 1_796_378_400_123_456_000


@pytest.mark.parametrize(
    "lines, labels, wanted",
    [
        pytest.param([LogLine("paid", AT)], {}, [("{}", [(NS, "paid")])], id="one line, no labels"),
        pytest.param(
            [LogLine("a", AT), LogLine("é\nb", AT)],
            {"service": "web", "container": 'we"b\\1'},
            [('{service="web", container="we\\"b\\\\1"}', [(NS, "a"), (NS, "é\nb")])],
            id="labels escaped as Prometheus writes them",
        ),
    ],
)
def test_lines_are_encoded_as_alloy_sends_them(lines, labels, wanted):
    assert streams(snappy(push_request(lines, labels))) == wanted


def test_a_large_block_uses_a_long_literal():
    data = bytes(range(256)) * 400
    assert unsnappy(snappy(data)) == data


async def test_sending_lines(doorman, server):
    await doorman.logs.send(["one", LogLine("two", AT)], service="web")
    request = server.to_doorman()[-1]
    assert (request.headers["content-type"], request.headers["content-encoding"]) == ("application/x-protobuf", "snappy")
    [(labels, entries)] = streams(request.body)
    assert (labels, [line for _, line in entries], entries[1][0]) == ('{service="web"}', ["one", "two"], NS)


async def test_many_lines_go_in_batches_under_a_mebibyte(doorman, server):
    await doorman.logs.send(["x" * 1000] * 2500)
    sizes = [len(unsnappy(request.body)) for request in server.to_doorman()]
    assert len(sizes) == 3
    assert max(sizes) <= 1024 * 1024
    assert sum(len(entries) for request in server.to_doorman() for _, entries in streams(request.body)) == 2500


async def test_nothing_to_send_sends_nothing(doorman, server):
    await doorman.logs.send([])
    assert server.sent == []


async def test_a_refused_batch_raises(doorman, server):
    server.on(
        "POST", "/logs", httpx.Response(400, json={"detail": "A line is dated more than an hour ago or more than five minutes ahead."})
    )
    with pytest.raises(DoormanError, match="an hour ago") as refused:
        await doorman.logs.send(["late"])
    assert refused.value.status == 400


def test_a_naive_time_is_refused():
    with pytest.raises(ValueError, match="time zone"):
        LogLine("x", datetime.fromisoformat("2026-12-04T10:00:00"))
