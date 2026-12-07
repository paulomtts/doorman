import pytest

from app.kernel.logic.refill import MICRO, refilled, resettled, wait_for
from app.kernel.refill import DAILY, MONTHLY, STEADY, WEEKLY, Refill

HOUR = 3600
T = 1_767_225_600 * MICRO


def s(n: int) -> int:
    """`n` seconds in epoch microseconds."""
    return n * MICRO


@pytest.mark.parametrize(
    "amount, capacity, refill, at, now, expected",
    [
        pytest.param(5, 100, Refill(), T, T + s(9999), (5, T), id="never adds nothing"),
        pytest.param(0, 100, Refill(STEADY, 100, HOUR), T, T + s(36), (1, T + s(36)), id="one credit every 36 seconds"),
        pytest.param(0, 100, Refill(STEADY, 100, HOUR), T, T + s(35), (0, T), id="time not yet a credit is kept"),
        pytest.param(0, 100, Refill(STEADY, 100, HOUR), T, T + s(71), (1, T + s(36)), id="the rest is kept after a credit"),
        pytest.param(
            99,
            100,
            Refill(STEADY, 100, HOUR),
            T,
            T + s(7200),
            (100, T + s(7200)),
            id="stops at capacity and banks no time",
        ),
        pytest.param(100, 100, Refill(STEADY, 100, HOUR), T, T + s(7200), (100, T + s(7200)), id="a full balance earns nothing"),
        pytest.param(-3, 100, Refill(STEADY, 100, HOUR), T, T + s(72), (-1, T + s(72)), id="steady pays a debt off"),
        pytest.param(0, 10, Refill(STEADY, 3, 1), T, T + 1_000_000, (3, T + 1_000_000), id="n that does not divide the second"),
        pytest.param(0, 10, Refill(STEADY, 3, 1), T, T + 400_000, (1, T + 333_334), id="time used is rounded up"),
        pytest.param(5, 100, Refill(STEADY, 100, HOUR), T, T - s(10), (5, T), id="a clock that reads earlier changes nothing"),
        pytest.param(5, 100, Refill(DAILY), T - s(1), T, (100, T), id="midnight UTC fills it"),
        pytest.param(5, 100, Refill(DAILY), T, T + s(86399), (5, T), id="the same day does not"),
        pytest.param(-7, 100, Refill(DAILY), T - s(1), T + s(5), (100, T + s(5)), id="a reset wipes a debt"),
        pytest.param(5, 100, Refill(WEEKLY), T, T + s(4 * 86400), (100, T + s(4 * 86400)), id="Monday 2026-01-05 00:00"),
        pytest.param(5, 100, Refill(WEEKLY), T, T + s(4 * 86400) - 1, (5, T), id="Sunday night does not"),
        pytest.param(
            5,
            100,
            Refill(MONTHLY),
            T + s(30 * 86400),
            T + s(31 * 86400),
            (100, T + s(31 * 86400)),
            id="the 1st of February",
        ),
        pytest.param(
            5,
            100,
            Refill(MONTHLY),
            T + s(58 * 86400),
            T + s(59 * 86400),
            (100, T + s(59 * 86400)),
            id="the 1st of March 2026, after 28 days",
        ),
    ],
)
def test_refilled(amount, capacity, refill, at, now, expected):
    assert refilled(amount, capacity, refill, at, now) == expected


@pytest.mark.parametrize(
    "amount, wanted, capacity, refill, at, now, seconds",
    [
        pytest.param(0, 3, 100, Refill(), T, T, None, id="never refills"),
        pytest.param(0, 3, 100, Refill(STEADY, 100, HOUR), T, T, 108, id="three credits at 36 seconds each"),
        pytest.param(0, 1, 100, Refill(STEADY, 100, HOUR), T, T + s(35), 1, id="time already earned counts"),
        pytest.param(-5, 1, 100, Refill(STEADY, 100, HOUR), T, T, 216, id="a debt is paid off first"),
        pytest.param(0, 3, 100, Refill(DAILY), T, T + s(10), 86390, id="until the next midnight UTC"),
        pytest.param(0, 3, 100, Refill(MONTHLY), T, T, 2678400, id="until the 1st of February"),
        pytest.param(0, 101, 100, Refill(STEADY, 100, HOUR), T, T, None, id="more than the capacity"),
    ],
)
def test_wait_for(amount, wanted, capacity, refill, at, now, seconds):
    assert wait_for(amount, wanted, capacity, refill, at, now) == seconds


OLD_CAPACITY = 100
OLD_REFILL = Refill(STEADY, 100, HOUR)
NOW = T + s(360)


@pytest.mark.parametrize(
    "amount, capacity, refill, at, now, new_capacity, new_refill, expected",
    [
        pytest.param(40, OLD_CAPACITY, OLD_REFILL, T, NOW, OLD_CAPACITY, OLD_REFILL, (40, T), id="nothing at all"),
        pytest.param(40, OLD_CAPACITY, OLD_REFILL, T, NOW, 200, OLD_REFILL, (50, NOW), id="refill earned first, then the clock starts now"),
        pytest.param(40, OLD_CAPACITY, OLD_REFILL, T, NOW, 30, OLD_REFILL, (30, NOW), id="cut to the new capacity"),
        pytest.param(-9, OLD_CAPACITY, OLD_REFILL, T, NOW, OLD_CAPACITY, Refill(), (1, NOW), id="a new refill"),
        pytest.param(-9, OLD_CAPACITY, Refill(), T, NOW, 50, Refill(), (-9, NOW), id="a debt is kept"),
        pytest.param(
            40,
            OLD_CAPACITY,
            OLD_REFILL,
            T + s(36),
            T,
            200,
            OLD_REFILL,
            (40, T + s(36)),
            id="a clock that reads earlier does not move the clock back",
        ),
        pytest.param(
            5,
            OLD_CAPACITY,
            Refill(DAILY),
            T - s(1),
            T + s(5),
            50,
            Refill(DAILY),
            (50, T + s(5)),
            id="a reset that passed fills first, then is cut to the new capacity",
        ),
    ],
)
def test_resettled(amount, capacity, refill, at, now, new_capacity, new_refill, expected):
    assert resettled(amount, capacity, refill, at, now, new_capacity, new_refill) == expected
