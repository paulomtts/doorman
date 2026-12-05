"""Use case: an app reads the deliveries it sent, by ID."""

import pytest

from app.modules.relay.contract import DeliveriesRead, DeliveryView, ReadDeliveries, Rejected, Unknown, Unreachable
from app.modules.relay.domain.delivery import FAILED, JOB, PENDING
from tests.modules.relay.application.helpers import controller
from tests.modules.relay.builders import a_record, an_id

ID_RULE = "A delivery's ID is 1 to 100 characters, with no control or surrogate characters."
OWN = a_record(1)
FAILED_ONE = a_record(2, status=FAILED, attempts=6, http_status=500)
ANOTHER_S = a_record(3, sender="crm")


def a_view(number, status=PENDING, attempts=0, http_status=None):
    return DeliveryView(an_id(number), JOB, "shop", "refund", status, attempts, http_status, None)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(records=[OWN]), ReadDeliveries("billing", (an_id(1),)), DeliveriesRead((a_view(1),)), id="its own delivery is read"
        ),
        pytest.param(
            dict(records=[OWN, FAILED_ONE]),
            ReadDeliveries("billing", (an_id(2), an_id(1), an_id(2))),
            DeliveriesRead((a_view(2, FAILED, 6, 500), a_view(1))),
            id="several are read once each, in the order named",
        ),
        pytest.param(dict(records=[ANOTHER_S]), ReadDeliveries("billing", (an_id(3),)), Unknown(), id="another sender's ID is unknown"),
        pytest.param(dict(records=[OWN]), ReadDeliveries("billing", (an_id(9),)), Unknown(), id="an ID never given is unknown"),
        pytest.param(dict(records=[OWN]), ReadDeliveries("billing", (an_id(1), an_id(9))), Unknown(), id="one unknown among known"),
        pytest.param(
            dict(),
            ReadDeliveries("billing", tuple(an_id(i) for i in range(101))),
            Rejected("Name 1 to 100 deliveries at a time."),
            id="101 IDs",
        ),
        pytest.param(dict(), ReadDeliveries("billing", ()), Rejected("Name 1 to 100 deliveries at a time."), id="no ID"),
        pytest.param(dict(), ReadDeliveries("billing", ("a\ud800",)), Rejected(ID_RULE), id="a lone surrogate in an ID"),
        pytest.param(dict(down=True), ReadDeliveries("billing", (an_id(1),)), Unreachable(), id="the database is down"),
    ],
)
def test_read_deliveries(given, when, then):
    assert controller(**given).read(when) == then
