import re
from datetime import UTC, datetime

from app.modules.relay.domain.delivery import JOB, PENDING, Record, Waiting
from app.modules.relay.domain.peer import Peer
from app.modules.relay.domain.values import DeliveryId

NOW = datetime(2026, 1, 1, tzinfo=UTC)
NOW_S = int(NOW.timestamp())
JOBS_URL = "https://shop.example/hooks/jobs"
BILLING_URL = "https://shop.example/hooks/billing"
SHOP_ENDPOINTS = {"jobs": (JOBS_URL, None), "billing": (BILLING_URL, "hooks")}
SHOP_ACCEPTS = {"print-label": ("jobs", ()), "refund": ("billing", ("billing",))}


class AnId:
    """Equal to any ID a delivery is given: 32 lowercase hexadecimal digits."""

    def __eq__(self, other):
        return isinstance(other, str) and re.fullmatch(r"[0-9a-f]{32}", other) is not None

    def __repr__(self):
        return "AN_ID"


AN_ID = AnId()


def a_peer(name="shop", disabled=False, cut_off=None, endpoints=None, accepts=None, publishes=None):
    """By default `shop`: it takes `print-label` from itself only, and `refund` from itself and `billing`."""
    return Peer(
        name,
        disabled,
        cut_off,
        SHOP_ENDPOINTS if endpoints is None else endpoints,
        SHOP_ACCEPTS if accepts is None else accepts,
        {} if publishes is None else publishes,
    )


def an_id(number):
    return DeliveryId(f"{number:032x}")


def a_record(number=1, sender="billing", receiver="shop", name="refund", status=PENDING, attempts=0, http_status=None):
    return Record(an_id(number), JOB, sender, receiver, name, status, attempts, http_status, None)


def records(count, sender="billing", receiver="shop", status=PENDING, start=1):
    return [a_record(number, sender, receiver, status=status) for number in range(start, start + count)]


def a_job(number=1, sender="billing", receiver="shop", name="refund", payload='{"order": 42}', expires_at=NOW_S + 3600):
    return Waiting(an_id(number), JOB, sender, receiver, name, payload, expires_at)
