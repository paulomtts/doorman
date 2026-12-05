from datetime import UTC, datetime, timedelta

from app.kernel.refill import STEADY, Refill
from app.modules.credits.contract import Balance

NOW = datetime(2026, 1, 1, tzinfo=UTC)
NOW_MICRO = int(NOW.timestamp()) * 1_000_000
HOURLY_100 = Refill(STEADY, 100, 3600)
"""100 credits an hour: 1 every 36 seconds."""


def a_balance(name="ai", amount=10, capacity=10, refill=Refill()):
    return Balance(name, amount, capacity, refill)


def seconds_later(seconds):
    return NOW + timedelta(seconds=seconds)
