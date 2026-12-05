import pytest

from app.modules.logs.domain.batch import LONGEST_LINE, Batch, Entry, Stream
from app.modules.logs.domain.errors import BatchInvalid
from tests.modules.logs.builders import MINUTE, NOW_NS, a_batch, a_record


@pytest.mark.parametrize(
    "labels, details",
    [
        pytest.param({"service": "api", "container": "billing-api-1"}, {"service": "api", "container": "billing-api-1"}, id="kept"),
        pytest.param({"app": "reports", "service": "api"}, {"service": "api"}, id="a claimed app name is dropped"),
        pytest.param(
            {"service_name": "keycloak", "job": "x", "container_name": "keycloak"},
            {},
            id="labels that could name another source are dropped",
        ),
        pytest.param({"filename": "/var/log/a b.log"}, {}, id="any other label is dropped, whatever it holds"),
        pytest.param({}, {}, id="no labels"),
    ],
)
def test_only_the_service_and_container_are_kept_beside_each_line(labels, details):
    assert a_batch("started", labels=labels).records(NOW_NS) == (a_record(details=details),)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("/billing-1", id="a leading slash"),
        pytest.param("api server", id="a space"),
        pytest.param("", id="empty"),
        pytest.param("a" * 129, id="too long"),
        pytest.param('api"}', id="quotes and braces"),
        pytest.param("api\n", id="a line break"),
    ],
)
def test_a_kept_label_that_is_not_a_plain_name_refuses_the_batch(value):
    with pytest.raises(BatchInvalid):
        a_batch(labels={"container": value}).records(NOW_NS)


@pytest.mark.parametrize(
    "at",
    [
        pytest.param(NOW_NS - 60 * MINUTE, id="an hour old"),
        pytest.param(NOW_NS + 5 * MINUTE, id="five minutes ahead"),
    ],
)
def test_a_line_dated_near_now_is_kept(at):
    assert a_batch("started", at=at).records(NOW_NS) == (a_record(at=at),)


@pytest.mark.parametrize(
    "at, line",
    [
        pytest.param(NOW_NS - 60 * MINUTE - 1, "started", id="older than an hour"),
        pytest.param(NOW_NS + 5 * MINUTE + 1, "started", id="more than five minutes ahead"),
        pytest.param(0, "started", id="dated at the epoch"),
        pytest.param(NOW_NS, "é" * (LONGEST_LINE // 2 + 1), id="a line too long, counted in bytes"),
    ],
)
def test_a_line_out_of_bounds_refuses_the_batch(at, line):
    with pytest.raises(BatchInvalid):
        a_batch(line, at=at).records(NOW_NS)


def test_the_longest_line_is_kept():
    assert len(a_batch("x" * LONGEST_LINE).records(NOW_NS)) == 1


def test_every_stream_s_lines_are_kept_in_order_with_their_own_details():
    batch = Batch(
        (
            Stream({"service": "api"}, (Entry(NOW_NS, "one"), Entry(NOW_NS - 1, "two"))),
            Stream({"service": "worker", "container": "w-1"}, (Entry(NOW_NS, "three"),)),
        )
    )
    assert batch.records(NOW_NS) == (
        a_record("one"),
        a_record("two", at=NOW_NS - 1),
        a_record("three", details={"service": "worker", "container": "w-1"}),
    )


def test_an_empty_batch_has_nothing_to_store():
    assert Batch(()).records(NOW_NS) == ()


@pytest.mark.parametrize(
    "record, size",
    [
        pytest.param(a_record("héllo", details={}), 6, id="a line counts its bytes, not its characters"),
        pytest.param(a_record("one", details={"service": "api", "container": "w-1"}), 3 + 10 + 12, id="the kept labels count too"),
    ],
)
def test_size(record, size):
    assert record.size == size
