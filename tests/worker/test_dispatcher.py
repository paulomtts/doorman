"""The dispatcher's loop, over a fake relay controller: it claims only for the threads that are free, hands each
attempt to a thread of its own, pauses only after a round that claimed nothing, sweeps every 30 seconds, and goes on
whatever comes out of the controller."""

import threading
import time
from unittest.mock import Mock

from app.modules.relay.contract import (
    Attempt,
    Busy,
    ClaimDeliveries,
    Claimed,
    DeliverAttempt,
    Delivered,
    DeliveryId,
    Failed,
    Lost,
    Retrying,
    SweepQueue,
    Swept,
    Unreachable,
)
from app.worker.dispatcher import Dispatcher


def attempt(number: int) -> Attempt:
    return Attempt(DeliveryId(f"d{number}"), "shop", 1, "http://shop.example/hooks?k=v", "token-for-shop", '{"payload":1}', 0)


def relay(claims: list | None = None, deliver: object = None, sweep: object = None) -> Mock:
    """A fake relay controller. `claims` are what each `claim` returns, in turn, and then nothing is claimed."""
    answers = iter(claims or [])
    fake = Mock()
    fake.claim.side_effect = lambda command: next(answers, Claimed(()))
    fake.deliver.side_effect = deliver or (lambda command: Delivered())
    fake.sweep.side_effect = sweep or (lambda command: Swept(0, 0))
    return fake


class Ticking:
    """A stop event and a clock together: each pause moves the clock on by the pause, and the loop is stopped once it
    has gone round `rounds` times. Every pause is recorded."""

    def __init__(self, rounds: int, log: list | None = None):
        self.rounds, self.now, self.pauses = rounds, 0.0, []
        self.log = log if log is not None else []

    def clock(self) -> float:
        return self.now

    def is_set(self) -> bool:
        self.rounds -= 1
        return self.rounds < 0

    def wait(self, seconds: float) -> bool:
        self.pauses.append(seconds)
        self.log.append("pause")
        self.now += seconds
        return False


class Stopping(threading.Event):
    """A stop that is set, as SIGTERM sets it, as soon as one attempt has been claimed."""

    def after_claiming(self, command):
        self.set()
        return Claimed((attempt(1),))


def test_a_round_hands_every_claimed_attempt_to_a_thread():
    attempts = (attempt(1), attempt(2), attempt(3))
    fake = relay([Claimed(attempts)])
    dispatcher = Dispatcher(fake)

    claimed = dispatcher.round()

    assert dispatcher.drain(5)
    assert claimed == 3
    assert fake.claim.call_args_list[0].args == (ClaimDeliveries(20),)
    assert sorted(call.args[0].attempt.id for call in fake.deliver.call_args_list) == ["d1", "d2", "d3"]
    assert all(isinstance(call.args[0], DeliverAttempt) for call in fake.deliver.call_args_list)


def test_each_attempt_has_a_thread_of_its_own():
    release, inside = threading.Event(), []

    def deliver(command):
        inside.append(threading.current_thread().name)
        release.wait(5)
        return Delivered()

    dispatcher = Dispatcher(relay([Claimed((attempt(1), attempt(2), attempt(3)))], deliver=deliver))
    dispatcher.round()
    deadline = time.monotonic() + 5
    while len(inside) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    release.set()

    assert dispatcher.drain(5)
    assert len(set(inside)) == 3


def test_a_round_asks_only_for_the_threads_that_are_free():
    release = threading.Event()

    def deliver(command):
        release.wait(5)
        return Delivered()

    fake = relay([Claimed((attempt(1), attempt(2)))], deliver=deliver)
    dispatcher = Dispatcher(fake, threads=2)

    first = dispatcher.round()
    second = dispatcher.round()
    asked_while_busy = [call.args[0] for call in fake.claim.call_args_list[1:]]
    release.set()
    assert dispatcher.drain(5)
    dispatcher.round()

    assert (first, second) == (2, 0)
    assert asked_while_busy in ([], [ClaimDeliveries(0)])
    assert fake.claim.call_args_list[-1].args == (ClaimDeliveries(2),)


def test_an_idle_round_is_followed_by_a_pause_and_a_busy_one_is_not():
    log = []
    stop = Ticking(rounds=3, log=log)
    claims = iter([Claimed((attempt(1),)), Claimed(()), Claimed((attempt(2),))])

    def claim(command):
        claimed = next(claims)
        log.append(f"claimed {len(claimed.attempts)}")
        return claimed

    fake = relay()
    fake.claim.side_effect = claim
    dispatcher = Dispatcher(fake, pause=1.5, clock=stop.clock)

    dispatcher.run(stop)

    assert log == ["claimed 1", "claimed 0", "pause", "claimed 1"]
    assert stop.pauses == [1.5]


def test_the_sweep_runs_every_30_seconds():
    stop = Ticking(rounds=10)
    fake = relay()
    dispatcher = Dispatcher(fake, pause=10.0, clock=stop.clock)

    dispatcher.run(stop)

    assert stop.now == 100.0
    assert fake.sweep.call_count == 4
    assert {call.args for call in fake.sweep.call_args_list} == {(SweepQueue(),)}


def test_a_sweep_another_dispatcher_is_running_waits_for_the_next_turn():
    stop = Ticking(rounds=4)
    fake = relay(sweep=lambda command: Busy())
    dispatcher = Dispatcher(fake, pause=10.0, clock=stop.clock)

    dispatcher.run(stop)

    assert fake.sweep.call_count == 2


def test_an_unreachable_database_does_not_stop_the_loop():
    stop = Ticking(rounds=5)
    fake = relay(sweep=lambda command: Unreachable())
    fake.claim.side_effect = lambda command: Unreachable()
    dispatcher = Dispatcher(fake, pause=1.0, clock=stop.clock)

    dispatcher.run(stop)

    assert fake.claim.call_count == 5
    assert stop.pauses == [1.0] * 5


def test_an_unexpected_error_or_answer_does_not_stop_the_loop():
    stop = Ticking(rounds=4)
    answers = iter([RuntimeError("boom"), None, Claimed((attempt(1),)), ValueError("again")])

    def claim(command):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def sweep(command):
        raise RuntimeError("the sweep broke")

    fake = relay(sweep=sweep)
    fake.claim.side_effect = claim
    dispatcher = Dispatcher(fake, pause=40.0, clock=stop.clock)

    dispatcher.run(stop)

    assert dispatcher.drain(5)
    assert fake.claim.call_count == 4
    assert stop.pauses == [40.0, 40.0, 40.0]
    assert fake.sweep.call_count == 3
    assert [call.args[0].attempt.id for call in fake.deliver.call_args_list] == ["d1"]


def test_a_failure_inside_one_delivery_does_not_stop_the_others():
    def deliver(command):
        if command.attempt.id == "d2":
            raise RuntimeError("one delivery broke")
        return Delivered()

    fake = relay([Claimed((attempt(1), attempt(2), attempt(3)))], deliver=deliver)
    dispatcher = Dispatcher(fake, threads=3)

    dispatcher.round()
    assert dispatcher.drain(5)
    dispatcher.round()

    assert sorted(call.args[0].attempt.id for call in fake.deliver.call_args_list) == ["d1", "d2", "d3"]
    assert fake.claim.call_args_list[-1].args == (ClaimDeliveries(3),)


def test_every_answer_a_delivery_may_get_frees_its_thread():
    answers = iter([Retrying(), Failed(), Lost(), Unreachable(), None])
    fake = relay([Claimed(tuple(attempt(n) for n in range(5)))], deliver=lambda command: next(answers))
    dispatcher = Dispatcher(fake, threads=5)

    dispatcher.round()
    assert dispatcher.drain(5)
    dispatcher.round()

    assert fake.deliver.call_count == 5
    assert fake.claim.call_args_list[-1].args == (ClaimDeliveries(5),)


def test_a_stop_lets_a_delivery_in_flight_finish():
    finished = threading.Event()

    def deliver(command):
        time.sleep(0.2)
        finished.set()
        return Delivered()

    stop = Stopping()
    fake = relay(deliver=deliver)
    fake.claim.side_effect = stop.after_claiming
    dispatcher = Dispatcher(fake, grace=5.0)

    dispatcher.run(stop)

    assert finished.is_set()
    assert fake.claim.call_count == 1


def test_a_stop_does_not_wait_for_a_delivery_that_hangs():
    release = threading.Event()

    def deliver(command):
        release.wait(30)
        return Delivered()

    stop = Stopping()
    fake = relay(deliver=deliver)
    fake.claim.side_effect = stop.after_claiming
    dispatcher = Dispatcher(fake, grace=0.2)

    started = time.monotonic()
    dispatcher.run(stop)
    took = time.monotonic() - started
    release.set()

    assert took < 2
    assert fake.deliver.call_count == 1
