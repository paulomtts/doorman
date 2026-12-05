"""How a credit balance refills over time: steadily, at a reset boundary, or never."""

from datetime import UTC, datetime, timedelta

from app.kernel.refill import DAILY, MONTHLY, STEADY, WEEKLY, Refill

MICRO = 1_000_000


def refilled(amount: int, capacity: int, refill: Refill, at: int, now: int) -> tuple[int, int]:
    """The amount as of `now` and the new refill clock, for a balance last refilled up to `at` (both epoch
    microseconds). Steady keeps the time not yet a whole credit; a reset fills to capacity once a boundary passes."""
    if refill.mode == STEADY:
        return _steady(amount, capacity, refill, at, now)
    if refill.mode in (DAILY, WEEKLY, MONTHLY):
        if _boundary(refill.mode, now) > at:
            return capacity, now
        return amount, at
    return amount, at


def wait_for(amount: int, wanted: int, capacity: int, refill: Refill, at: int, now: int) -> int | None:
    """Whole seconds, rounded up and at least 1, until the amount reaches `wanted`, or None if it never will by
    itself. Meant for after a take was refused, when the amount as of `now` is below `wanted`: called when it already
    reaches `wanted`, it still answers 1 (or None under `never`), not 0."""
    if wanted > capacity or refill.mode not in (STEADY, DAILY, WEEKLY, MONTHLY):
        return None
    amount, at = refilled(amount, capacity, refill, at, now)
    if refill.mode == STEADY:
        needed = max(wanted - amount, 0)
        ready = at + -(-needed * refill.per * MICRO // refill.amount)
    else:
        ready = _next_boundary(refill.mode, now)
    return max(-(-(ready - now) // MICRO), 1)


def resettled(amount: int, capacity: int, refill: Refill, at: int, now: int, new_capacity: int, new_refill: Refill) -> tuple[int, int]:
    """The amount and refill clock of an existing balance given new settings: untouched when they are the same;
    otherwise what the old settings earned up to `now`, cut to the new capacity, with the clock starting at `now`. A
    clock that reads earlier than `at` leaves the clock at `at`, so time already paid out is not earned again."""
    if capacity == new_capacity and refill == new_refill:
        return amount, at
    amount, _ = refilled(amount, capacity, refill, at, now)
    return min(amount, new_capacity), max(at, now)


def _steady(amount: int, capacity: int, refill: Refill, at: int, now: int) -> tuple[int, int]:
    """Steady refill: whole credits earned since `at`, keeping the time not yet a credit while below capacity."""
    if now <= at:
        return amount, at
    if amount >= capacity:
        return amount, now
    earned = (now - at) * refill.amount // (refill.per * MICRO)
    if amount + earned >= capacity:
        return capacity, now
    return amount + earned, at + -(-earned * refill.per * MICRO // refill.amount)


def _boundary(mode: str, now: int) -> int:
    """The latest reset boundary at or before `now`, in epoch microseconds."""
    day = datetime.fromtimestamp(now // MICRO, UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if mode == WEEKLY:
        day -= timedelta(days=day.weekday())
    elif mode == MONTHLY:
        day = day.replace(day=1)
    return int(day.timestamp()) * MICRO


def _next_boundary(mode: str, now: int) -> int:
    """The first reset boundary after `now`, in epoch microseconds."""
    start = datetime.fromtimestamp(_boundary(mode, now) // MICRO, UTC)
    if mode == DAILY:
        following = start + timedelta(days=1)
    elif mode == WEEKLY:
        following = start + timedelta(days=7)
    else:
        following = start.replace(year=start.year + start.month // 12, month=start.month % 12 + 1)
    return int(following.timestamp()) * MICRO
