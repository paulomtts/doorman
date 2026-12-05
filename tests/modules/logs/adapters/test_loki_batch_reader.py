"""Reading what Alloy sends, with the real decoder. The first two bodies were captured from Alloy v1.22.0's `loki.write`."""

import time
import tracemalloc

import pytest

from app.modules.logs.adapters.loki_batch_reader import LokiBatchReader
from app.modules.logs.domain.batch import LONGEST_LINE, MOST_BYTES, MOST_ENTRIES, MOST_STREAMS, NS, Batch, Entry, Stream
from app.modules.logs.domain.errors import BatchInvalid, BatchTooLarge
from app.platform.loki import MOST_LABELS

FROM_A_FILE = bytes.fromhex(
    "4bf04a0a490a257b66696c656e616d653d222f6c6f67732f612e6c6f67222c206a6f623d2270726f6265227d12200a0c08b6d8cad80610d9d2d1a103121068"
    "656c6c6f2070726f6265206c696e65"
)
WITH_METADATA = bytes.fromhex(
    "8d01f08c0a8a010a347b6170703d226f74686572222c2066696c656e616d653d222f6c6f67732f622e6c6f67222c20736572766963653d22617069227d12"
    "280a0c08d5d8cad80610a8fe9dde0212086c696e65206f6e651a0e0a057472616365120570726f626512280a0c08d5d8cad80610a9929fde0212086c696e"
    "652074776f1a0e0a057472616365120570726f6265"
)


def varint(value):
    out = bytearray()
    while value > 0x7F:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    return bytes(out + bytes([value]))


def field(number, payload):
    return varint(number << 3 | 2) + varint(len(payload)) + payload


def literal(data):
    """Snappy's block format, every byte a literal."""
    if not data:
        return varint(0)
    return varint(len(data)) + bytes([63 << 2]) + (len(data) - 1).to_bytes(4, "little") + data


SENT = 1_700_000_000
SENT_NS = SENT * NS + 5
FROM_A_FILE_NS, WITH_METADATA_NS = 1796385846875850073, 1796385877734494504


def an_entry(line=b"started", seconds=varint(SENT)):
    return field(2, field(1, b"\x08" + seconds + b"\x10" + varint(5)) + field(2, line))


def a_request(labels=b'{service="api"}', line=b"started", seconds=varint(SENT), extra=b""):
    return field(1, field(1, labels) + an_entry(line, seconds) + extra)


def read(body, now=SENT_NS):
    return LokiBatchReader().read(body, now)


@pytest.mark.parametrize(
    "body, now, batch",
    [
        pytest.param(
            FROM_A_FILE,
            FROM_A_FILE_NS,
            Batch((Stream({"filename": "/logs/a.log", "job": "probe"}, (Entry(FROM_A_FILE_NS, "hello probe line"),)),)),
            id="a line read from a file",
        ),
        pytest.param(
            WITH_METADATA,
            WITH_METADATA_NS,
            Batch(
                (
                    Stream(
                        {"app": "other", "filename": "/logs/b.log", "service": "api"},
                        (Entry(WITH_METADATA_NS, "line one"), Entry(1796385877734513449, "line two")),
                    ),
                )
            ),
            id="structured metadata is not read",
        ),
        pytest.param(
            literal(a_request(b'{a="say \\"hi\\"\\n", b="back\\\\slash",c="x",  d="y"}')),
            SENT_NS,
            Batch((Stream({"a": 'say "hi"\n', "b": "back\\slash", "c": "x", "d": "y"}, (Entry(SENT_NS, "started"),)),)),
            id="escaped label values",
        ),
        pytest.param(literal(b""), SENT_NS, Batch(()), id="an empty request"),
        pytest.param(
            literal(a_request(extra=b"\x18\x07" + b"\x21" + bytes(8) + b"\x2d" + bytes(4))),
            SENT_NS,
            Batch((Stream({"service": "api"}, (Entry(SENT_NS, "started"),)),)),
            id="fields it does not know are skipped",
        ),
    ],
)
def test_a_batch_is_read_as_sent(body, now, batch):
    assert read(body, now) == batch


REPEATING = b"abcd" * 3 + b"a" * 6


def with_copies(abcd_twice, six_a):
    """The request of a line that repeats, its first four bytes literal and the rest copied."""
    request = a_request(line=REPEATING)
    head = request[: -len(REPEATING) + 4]
    return varint(len(request)) + literal(head)[len(varint(len(head))) :] + abcd_twice + b"\x00a" + six_a


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(with_copies(b"\x11\x04", b"\x05\x01"), id="copies with a one-byte offset, one overlapping"),
        pytest.param(with_copies(b"\x1e\x04\x00", b"\x12\x01\x00"), id="copies with a two-byte offset"),
        pytest.param(with_copies(b"\x1f\x04\x00\x00\x00", b"\x13\x01\x00\x00\x00"), id="copies with a four-byte offset"),
    ],
)
def test_copies_are_unpacked(body):
    assert read(body) == Batch((Stream({"service": "api"}, (Entry(SENT_NS, REPEATING.decode()),)),))


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(varint(MOST_BYTES + 1), id="a block that says it is larger than the limit"),
        pytest.param(varint(1 << 32) + b"\x00a", id="a block that says it is four gigabytes"),
    ],
)
def test_a_batch_that_unpacks_too_large_is_refused_before_unpacking(body):
    with pytest.raises(BatchTooLarge):
        read(body)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"", id="nothing"),
        pytest.param(b"\x05\x10ab", id="a literal past the end"),
        pytest.param(b"\x08\x00a\x11\x09", id="a copy before the start"),
        pytest.param(b"\x02\x00a\x05\x01", id="a copy past the declared size"),
        pytest.param(b"\x09\x00a", id="less than the declared size"),
        pytest.param(b"\x05\x00a\x01\x00", id="a copy with offset zero"),
        pytest.param(b"\x05\x04\x0a\x00", id="a block shorter than it says, though what it holds reads as a request"),
        pytest.param(literal(b"\x0b"), id="an unknown wire type"),
        pytest.param(literal(b"\x08\x01"), id="a stream that is a number"),
        pytest.param(literal(b"\x0a\x09short"), id="a message past its end"),
        pytest.param(literal(a_request(line=b"\xff\xfe")), id="a line that is not UTF-8"),
        pytest.param(literal(a_request(labels=b"service=api")), id="labels without braces"),
        pytest.param(literal(a_request(labels=b'{service="api" job="x"}')), id="labels without a comma"),
        pytest.param(literal(a_request(labels=b'{service="a", service="b"}')), id="a label named twice"),
        pytest.param(literal(a_request(labels=b'{9lives="x"}')), id="a label name that is not a name"),
        pytest.param(literal(a_request(extra=b"\x18" + b"\xff" * 11)), id="a varint too long"),
        pytest.param(literal(a_request(labels=b'{a="' + b"x" * MOST_LABELS + b'"}')), id="labels longer than four kilobytes"),
        pytest.param(literal(a_request(seconds=varint(0))), id="a line dated at the epoch"),
        pytest.param(literal(a_request(line=b"x" * (LONGEST_LINE + 1))), id="a line too long"),
    ],
)
def test_a_body_that_is_not_the_push_protocol_or_breaks_a_rule_is_refused(body):
    with pytest.raises(BatchInvalid):
        read(body)


def test_a_block_that_outgrows_its_declared_size_stops_at_the_first_copy_past_it():
    tracemalloc.start()
    try:
        with pytest.raises(BatchInvalid):
            read(b"\x0a\x00a" + b"\xfe\x01\x00" * 20_000)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 400_000


def test_many_labels_within_the_limit_are_read():
    labels = b"{" + b",  ".join(b'l%d="v"' % number for number in range(350)) + b"}"
    assert (len(labels) <= MOST_LABELS, len(read(literal(a_request(labels=labels))).streams[0].labels)) == (True, 350)


def test_a_long_label_string_is_refused_at_once():
    labels = b"{" + b", ".join(b'l%d=""' % number for number in range(150_000)) + b"}"
    started = time.process_time()
    with pytest.raises(BatchInvalid):
        read(literal(a_request(labels=labels)))
    assert time.process_time() - started < 1


def streams(count, entries=1):
    return literal(b"".join(field(1, field(1, b'{service="api"}') + an_entry() * entries) for _ in range(count)))


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(streams(MOST_STREAMS + 1), id="too many streams"),
        pytest.param(streams(2, MOST_ENTRIES // 2 + 1), id="too many lines across streams"),
    ],
)
def test_a_batch_of_too_many_streams_or_lines_is_refused(body):
    with pytest.raises(BatchTooLarge):
        read(body)


def test_a_batch_of_as_many_streams_and_lines_as_allowed_is_read():
    widest, longest = read(streams(MOST_STREAMS)), read(streams(1, MOST_ENTRIES))
    assert (len(widest.streams), len(longest.streams[0].entries)) == (MOST_STREAMS, MOST_ENTRIES)


def test_a_million_empty_lines_are_refused_at_the_first_without_building_them_all():
    tracemalloc.start()
    try:
        with pytest.raises(BatchInvalid):
            read(literal(field(1, field(1, b'{service="api"}') + b"\x12\x00" * 1_000_000)))
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 20_000_000
