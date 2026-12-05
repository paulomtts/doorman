import json
from unittest.mock import Mock

import pytest

from app.kernel.errors import Unavailable
from app.modules.relay.adapters import loki_outcomes
from app.modules.relay.adapters.loki_outcomes import LokiOutcomes
from app.modules.relay.domain.delivery import DELIVERED, FAILED, JOB, Record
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


def test_the_line_holds_its_fields_in_order(monkeypatch):
    loki = Mock(spec=Loki)
    LokiOutcomes(loki).record(Record("d1", JOB, "billing", "shop", "refund", DELIVERED, 1, 204, None))
    line = loki.push.call_args.args[0][0]["values"][0][1]
    assert list(json.loads(line)) == ["id", "kind", "name", "sender", "receiver", "status", "attempts", "http_status"]


@pytest.mark.parametrize("error", [Unavailable("Loki did not answer."), LokiRefused("Loki answered 400.")])
def test_a_line_loki_does_not_take_is_lost_and_nothing_raises(error):
    loki = Mock(spec=Loki)
    loki.push.side_effect = error
    LokiOutcomes(loki).record(Record("d1", JOB, "billing", "shop", "refund", DELIVERED, 1, 204, None))
    loki.push.assert_called_once()


def test_a_skip_is_one_line_for_the_publisher_and_one_for_the_subscriber(monkeypatch):
    loki = Mock(spec=Loki)
    monkeypatch.setattr(loki_outcomes.time, "time_ns", lambda: AT)
    LokiOutcomes(loki).skipped(PublicationId("p1"), "shop", "crm", "order-shipped")
    (streams,) = loki.push.call_args.args
    line = {
        "publication": "p1",
        "event": "order-shipped",
        "publisher": "shop",
        "subscriber": "crm",
        "status": "skipped",
        "reason": "queue full",
    }
    assert [(stream["stream"], [(at, json.loads(text)) for at, text in stream["values"]]) for stream in streams] == [
        ({"app": "shop"}, [(str(AT), line)]),
        ({"app": "crm"}, [(str(AT), line)]),
    ]
    assert list(json.loads(streams[0]["values"][0][1])) == ["publication", "event", "publisher", "subscriber", "status", "reason"]


@pytest.mark.parametrize("error", [Unavailable("Loki did not answer."), LokiRefused("Loki answered 400.")])
def test_a_skip_s_line_loki_does_not_take_is_lost_and_nothing_raises(error):
    loki = Mock(spec=Loki)
    loki.push.side_effect = error
    LokiOutcomes(loki).skipped(PublicationId("p1"), "shop", "crm", "order-shipped")
    loki.push.assert_called_once()
