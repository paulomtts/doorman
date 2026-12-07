import json
from unittest.mock import Mock

import httpx
import pytest

from app.kernel.errors import Unavailable
from app.modules.relay.adapters import loki_outcomes
from app.modules.relay.adapters.loki_outcomes import LokiOutcomes
from app.modules.relay.domain.delivery import CANCELLED, DELIVERED, FAILED, JOB, Record, Skip
from app.modules.relay.domain.values import PublicationId
from app.platform.loki import Loki, LokiRefused

AT = 1_767_225_600_000_000_000
LINE = {"id": "d1", "kind": JOB, "name": "refund", "sender": "billing", "receiver": "shop", "status": DELIVERED}


def pushed(record, monkeypatch):
    loki = Mock(spec=Loki)
    monkeypatch.setattr(loki_outcomes.time, "time_ns", lambda: AT)
    LokiOutcomes(loki).record(record)
    (streams,) = loki.push.call_args.args
    return [(stream["stream"], [(at, json.loads(line)) for at, line in stream["values"]]) for stream in streams]


def test_a_final_status_is_one_line_for_the_sender_and_one_for_the_receiver(monkeypatch):
    line = LINE | {"attempts": 2, "http_status": 204}
    assert pushed(Record("d1", JOB, "billing", "shop", "refund", DELIVERED, 2, 204, None), monkeypatch) == [
        ({"app": "billing"}, [(str(AT), line)]),
        ({"app": "shop"}, [(str(AT), line)]),
    ]


def test_an_app_that_sent_itself_a_job_gets_one_line(monkeypatch):
    record = Record("d1", JOB, "shop", "shop", "print-label", FAILED, 6, None, None)
    assert pushed(record, monkeypatch) == [
        (
            {"app": "shop"},
            [
                (
                    str(AT),
                    {
                        "id": "d1",
                        "kind": JOB,
                        "name": "print-label",
                        "sender": "shop",
                        "receiver": "shop",
                        "status": FAILED,
                        "attempts": 6,
                        "http_status": None,
                    },
                )
            ],
        )
    ]


def test_the_line_holds_its_fields_in_order():
    loki = Mock(spec=Loki)
    LokiOutcomes(loki).record(Record("d1", JOB, "billing", "shop", "refund", DELIVERED, 1, 204, None))
    line = loki.push.call_args.args[0][0]["values"][0][1]
    assert list(json.loads(line)) == ["id", "kind", "name", "sender", "receiver", "status", "attempts", "http_status"]


ANY_ERROR = [Unavailable("Loki did not answer."), LokiRefused("Loki answered 400."), RuntimeError("a closed client"), ValueError("x")]


@pytest.mark.parametrize("error", ANY_ERROR)
def test_a_line_loki_does_not_take_is_lost_and_nothing_raises(error):
    loki = Mock(spec=Loki)
    loki.push.side_effect = error
    LokiOutcomes(loki).record(Record("d1", JOB, "billing", "shop", "refund", DELIVERED, 1, 204, None))
    loki.push.assert_called_once()


def skip_line(subscriber, publisher="shop"):
    return {
        "publication": "p1",
        "event": "order-shipped",
        "publisher": publisher,
        "subscriber": subscriber,
        "status": "skipped",
        "reason": "queue full",
    }


def test_skips_are_one_push_of_each_line_to_the_publisher_and_to_its_subscriber(monkeypatch):
    loki = Mock(spec=Loki)
    monkeypatch.setattr(loki_outcomes.time, "time_ns", lambda: AT)
    LokiOutcomes(loki).skipped((Skip(PublicationId("p1"), "shop", "order-shipped", ("crm", "billing")),))
    loki.push.assert_called_once()
    (streams,) = loki.push.call_args.args
    assert loki.push.call_args.kwargs == {"timeout": 2.0}
    assert [(stream["stream"], [(at, json.loads(text)) for at, text in stream["values"]]) for stream in streams] == [
        ({"app": "shop"}, [(str(AT), skip_line("crm")), (str(AT), skip_line("billing"))]),
        ({"app": "crm"}, [(str(AT), skip_line("crm"))]),
        ({"app": "billing"}, [(str(AT), skip_line("billing"))]),
    ]
    assert list(json.loads(streams[0]["values"][0][1])) == ["publication", "event", "publisher", "subscriber", "status", "reason"]


def test_a_publisher_that_skipped_itself_gets_its_line_once(monkeypatch):
    loki = Mock(spec=Loki)
    monkeypatch.setattr(loki_outcomes.time, "time_ns", lambda: AT)
    LokiOutcomes(loki).skipped((Skip(PublicationId("p1"), "shop", "order-shipped", ("shop",)),))
    (streams,) = loki.push.call_args.args
    assert [(stream["stream"], len(stream["values"])) for stream in streams] == [({"app": "shop"}, 1)]


def test_the_skips_push_waits_at_most_2_seconds():
    waited = []

    def handle(request):
        waited.append(request.extensions["timeout"])
        return httpx.Response(204)

    loki = Loki(httpx.Client(transport=httpx.MockTransport(handle), timeout=10), "http://loki:3100")
    LokiOutcomes(loki).skipped((Skip(PublicationId("p1"), "shop", "order-shipped", ("crm",)),))
    assert waited == [{"connect": 2, "read": 2, "write": 2, "pool": 2}]


def test_a_final_status_s_push_waits_at_most_2_seconds():
    waited = []

    def handle(request):
        waited.append(request.extensions["timeout"])
        return httpx.Response(204)

    loki = Loki(httpx.Client(transport=httpx.MockTransport(handle), timeout=10), "http://loki:3100")
    LokiOutcomes(loki).record(Record("d1", JOB, "billing", "shop", "refund", DELIVERED, 1, 204, None))
    assert waited == [{"connect": 2, "read": 2, "write": 2, "pool": 2}]


@pytest.mark.parametrize("error", ANY_ERROR)
def test_a_skip_s_line_loki_does_not_take_is_lost_and_nothing_raises(error):
    loki = Mock(spec=Loki)
    loki.push.side_effect = error
    LokiOutcomes(loki).skipped((Skip(PublicationId("p1"), "shop", "order-shipped", ("crm",)),))
    loki.push.assert_called_once()


def cancelled_line(number, receiver="shop"):
    return LINE | {"id": f"d{number}", "receiver": receiver, "status": CANCELLED, "attempts": 0, "http_status": None}


def test_many_deliveries_lines_are_one_push_to_each_sender_and_receiver(monkeypatch):
    loki = Mock(spec=Loki)
    monkeypatch.setattr(loki_outcomes.time, "time_ns", lambda: AT)
    records = (
        Record("d1", JOB, "billing", "shop", "refund", CANCELLED, 0, None, None),
        Record("d2", JOB, "billing", "crm", "refund", CANCELLED, 0, None, None),
        Record("d3", JOB, "billing", "billing", "refund", CANCELLED, 0, None, None),
    )
    LokiOutcomes(loki).records(records)
    loki.push.assert_called_once()
    (streams,) = loki.push.call_args.args
    assert loki.push.call_args.kwargs == {"timeout": 2.0}
    assert [(stream["stream"], [(at, json.loads(text)) for at, text in stream["values"]]) for stream in streams] == [
        ({"app": "billing"}, [(str(AT), cancelled_line(1)), (str(AT), cancelled_line(2, "crm")), (str(AT), cancelled_line(3, "billing"))]),
        ({"app": "shop"}, [(str(AT), cancelled_line(1))]),
        ({"app": "crm"}, [(str(AT), cancelled_line(2, "crm"))]),
    ]


def test_many_deliveries_push_waits_at_most_2_seconds():
    waited = []

    def handle(request):
        waited.append(request.extensions["timeout"])
        return httpx.Response(204)

    loki = Loki(httpx.Client(transport=httpx.MockTransport(handle), timeout=10), "http://loki:3100")
    LokiOutcomes(loki).records((Record("d1", JOB, "billing", "shop", "refund", CANCELLED, 0, None, None),))
    assert waited == [{"connect": 2, "read": 2, "write": 2, "pool": 2}]


@pytest.mark.parametrize("error", ANY_ERROR)
def test_many_deliveries_lines_loki_does_not_take_are_lost_and_nothing_raises(error):
    loki = Mock(spec=Loki)
    loki.push.side_effect = error
    LokiOutcomes(loki).records((Record("d1", JOB, "billing", "shop", "refund", CANCELLED, 0, None, None),))
    loki.push.assert_called_once()


def test_many_deliveries_lines_go_in_pushes_of_at_most_1000_lines():
    """600 deliveries, each a line for its sender and one for its receiver: 1,200 lines, in two pushes, each line once."""
    loki = Mock(spec=Loki)
    records = tuple(Record(f"d{n}", JOB, "billing", f"app-{n % 7}", "refund", CANCELLED, 0, None, None) for n in range(600))
    LokiOutcomes(loki).records(records)
    pushes = [
        [(stream["stream"]["app"], json.loads(line)["id"]) for stream in call.args[0] for _, line in stream["values"]]
        for call in loki.push.call_args_list
    ]
    assert [len(lines) for lines in pushes] == [1000, 200]
    assert sorted(line for lines in pushes for line in lines) == sorted(
        [("billing", f"d{n}") for n in range(600)] + [(f"app-{n % 7}", f"d{n}") for n in range(600)]
    )
    assert {call.kwargs["timeout"] for call in loki.push.call_args_list} == {2.0}


def test_no_deliveries_push_nothing():
    loki = Mock(spec=Loki)
    LokiOutcomes(loki).records(())
    loki.push.assert_not_called()


def test_a_push_that_fails_does_not_stop_the_next():
    loki = Mock(spec=Loki)
    loki.push.side_effect = [RuntimeError("one"), None]
    LokiOutcomes(loki).records(tuple(Record(f"d{n}", JOB, "billing", "shop", "refund", CANCELLED, 0, None, None) for n in range(600)))
    assert loki.push.call_count == 2


def test_the_skips_of_several_publishes_are_one_push(monkeypatch):
    """A dispatcher writes what several publishes left for it together, so a slow log server costs one wait."""
    loki = Mock(spec=Loki)
    monkeypatch.setattr(loki_outcomes.time, "time_ns", lambda: AT)
    skips = (Skip(PublicationId("p1"), "shop", "order-shipped", ("crm",)), Skip(PublicationId("p2"), "desk", "ticket-closed", ("crm",)))
    LokiOutcomes(loki).skipped(skips)
    loki.push.assert_called_once()
    (streams,) = loki.push.call_args.args
    second = {"publication": "p2", "event": "ticket-closed", "publisher": "desk", "subscriber": "crm", "status": "skipped"}
    assert [(stream["stream"], [json.loads(text) for _, text in stream["values"]]) for stream in streams] == [
        ({"app": "shop"}, [skip_line("crm")]),
        ({"app": "crm"}, [skip_line("crm"), second | {"reason": "queue full"}]),
        ({"app": "desk"}, [second | {"reason": "queue full"}]),
    ]


def test_skips_go_in_pushes_of_at_most_1000_lines():
    loki = Mock(spec=Loki)
    LokiOutcomes(loki).skipped(tuple(Skip(PublicationId(f"p{n}"), "shop", "order-shipped", ("crm", "billing")) for n in range(300)))
    assert [sum(len(stream["values"]) for stream in call.args[0]) for call in loki.push.call_args_list] == [1000, 200]


def test_no_skips_push_nothing():
    loki = Mock(spec=Loki)
    LokiOutcomes(loki).skipped(())
    loki.push.assert_not_called()
