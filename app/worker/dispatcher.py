import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

from app.modules.relay.application.controller import RelayController
from app.modules.relay.contract import (
    Attempt,
    ClaimDeliveries,
    Claimed,
    DeliverAttempt,
    Delivered,
    Failed,
    Lost,
    Retrying,
    SweepQueue,
    Unreachable,
)

log = logging.getLogger(__name__)

GRACE = 8.0
"""Seconds a stop waits for the attempts in flight; one still running then is left, and its lease runs out. Compose
waits 10 seconds before it kills."""


class Stop(Protocol):
    """What the loop needs of its stop: a `threading.Event`."""

    def is_set(self) -> bool: ...
    def wait(self, timeout: float | None = None) -> bool: ...


class Dispatcher:
    """Claims attempts for its free threads, hands each to a thread of its own, and sweeps the queue now and then. It
    decides nothing: the relay controller says what is due and writes what came of each attempt. Whatever comes out
    of the controller, an unexpected answer or an exception, is logged by its kind only and the loop goes on; no URL,
    token or payload is ever logged."""

    def __init__(
        self,
        relay: RelayController,
        threads: int = 20,
        pause: float = 1.0,
        sweep_every: float = 30.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        grace: float = GRACE,
    ):
        self._relay, self._threads, self._pause, self._sweep_every = relay, threads, pause, sweep_every
        self._clock, self._grace = clock, grace
        self._busy, self._changed = 0, threading.Condition()
        self._reachable = True

    def round(self) -> int:
        """Claims for the threads that are free, hands each attempt to one, and says how many it claimed. With no
        thread free it asks for nothing."""
        with self._changed:
            room = self._threads - self._busy
        if room <= 0:
            return 0
        try:
            answer = self._relay.claim(ClaimDeliveries(room))
        except Exception as error:
            log.error("A claim raised %s; the next round tries again.", type(error).__name__)
            return 0
        match answer:
            case Claimed(attempts):
                self._seen_reachable(True)
                for attempt in attempts:
                    self._start(attempt)
                return len(attempts)
            case Unreachable():
                self._seen_reachable(False)
            case _:
                log.error("A claim answered %s; the next round tries again.", type(answer).__name__)
        return 0

    def drain(self, timeout: float) -> bool:
        """Waits, at most `timeout` seconds, until no attempt is in flight; whether none is."""
        with self._changed:
            return self._changed.wait_for(lambda: self._busy == 0, timeout)

    def run(self, stop: Stop) -> None:
        """Rounds until `stop` is set: a pause only after a round that claimed nothing, and a sweep every
        `sweep_every` seconds. Once stopped it claims nothing more and waits for the attempts in flight, but not
        longer than the grace; an attempt still running is left to finish or to lose its lease."""
        due = self._clock()
        while not stop.is_set():
            if self._clock() >= due:
                self._sweep()
                due = self._clock() + self._sweep_every
            if self.round() == 0:
                stop.wait(self._pause)
        if not self.drain(self._grace):
            log.warning("Stopped with attempts still in flight; their leases will run out.")

    def _start(self, attempt: Attempt) -> None:
        with self._changed:
            self._busy += 1
        try:
            threading.Thread(target=self._deliver, args=(attempt,), name=f"deliver-{attempt.id}", daemon=True).start()
        except Exception as error:
            log.error("Delivery %s could not be started (%s); its lease will run out.", attempt.id, type(error).__name__)
            self._done()

    def _deliver(self, attempt: Attempt) -> None:
        try:
            answer = self._relay.deliver(DeliverAttempt(attempt))
            match answer:
                case Delivered() | Retrying() | Failed() | Lost():
                    pass
                case Unreachable():
                    log.warning("Delivery %s: its result could not be written; its lease will run out.", attempt.id)
                case _:
                    log.error("Delivery %s answered %s.", attempt.id, type(answer).__name__)
        except Exception as error:
            log.error("Delivery %s raised %s; its lease will run out.", attempt.id, type(error).__name__)
        finally:
            self._done()

    def _done(self) -> None:
        with self._changed:
            self._busy -= 1
            self._changed.notify_all()

    def _sweep(self) -> None:
        try:
            answer = self._relay.sweep(SweepQueue())
        except Exception as error:
            log.error("A sweep raised %s; the next one tries again.", type(error).__name__)
            return
        if isinstance(answer, Unreachable):
            self._seen_reachable(False)

    def _seen_reachable(self, reachable: bool) -> None:
        """Logs only a change, so a database that is down for an hour is one line, not one a second."""
        if reachable != self._reachable:
            self._reachable = reachable
            if reachable:
                log.info("The database is reachable again.")
            else:
                log.warning("The database is unreachable; trying again every round.")
