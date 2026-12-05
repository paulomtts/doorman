"""Use case: an app lists the deliveries it sent, 100 a page, in ID order."""

import pytest

from app.modules.relay.contract import DeliveriesListed, DeliveryView, ListDeliveries, Rejected, Unreachable
from app.modules.relay.domain.delivery import FAILED
from tests.modules.relay.application.helpers import controller
from tests.modules.relay.builders import a_record, records


def views(*rows):
    return tuple(DeliveryView(row.id, row.kind, row.receiver, row.name, row.status, row.attempts, row.http_status, None) for row in rows)


A_HUNDRED_AND_ONE = records(101)
MIXED = [a_record(1), a_record(2, status=FAILED, attempts=6), a_record(3, sender="crm"), a_record(4, sender="crm", status=FAILED)]


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(records=MIXED), ListDeliveries("billing"), DeliveriesListed(views(*MIXED[:2]), None), id="only what the app sent"
        ),
        pytest.param(
            dict(records=MIXED), ListDeliveries("billing", status="failed"), DeliveriesListed(views(MIXED[1]), None), id="a status filters"
        ),
        pytest.param(
            dict(records=MIXED),
            ListDeliveries("billing", status="done"),
            Rejected("A status is pending, delivering, delivered, failed, expired or cancelled."),
            id="a status that is not one of the six",
        ),
        pytest.param(
            dict(records=A_HUNDRED_AND_ONE),
            ListDeliveries("billing"),
            DeliveriesListed(views(*A_HUNDRED_AND_ONE[:100]), A_HUNDRED_AND_ONE[99].id),
            id="101 rows give 100 and the next",
        ),
        pytest.param(
            dict(records=A_HUNDRED_AND_ONE),
            ListDeliveries("billing", after=A_HUNDRED_AND_ONE[99].id),
            DeliveriesListed(views(A_HUNDRED_AND_ONE[100]), None),
            id="after continues, and the last page has no next",
        ),
        pytest.param(
            dict(records=MIXED),
            ListDeliveries("billing", publication="p\x00"),
            Rejected("A delivery's ID is 1 to 100 characters, with no control or surrogate characters."),
            id="a control character in a publication",
        ),
        pytest.param(
            dict(records=MIXED),
            ListDeliveries("billing", after="a\udfff"),
            Rejected("A delivery's ID is 1 to 100 characters, with no control or surrogate characters."),
            id="a lone surrogate in after",
        ),
        pytest.param(
            dict(records=MIXED), ListDeliveries("billing", publication="p1"), DeliveriesListed((), None), id="a publication filters"
        ),
        pytest.param(dict(down=True), ListDeliveries("billing"), Unreachable(), id="the database is down"),
    ],
)
def test_list_deliveries(given, when, then):
    assert controller(**given).list(when) == then
