from contextlib import contextmanager

from app.kernel.errors import Unavailable


class FakeLocks:
    """Records every key taken, and which are held right now. `busy` is a lock nobody gets."""

    def __init__(self, busy=False):
        self.taken, self.held, self.busy = [], set(), busy

    @contextmanager
    def hold(self, key):
        if self.busy:
            raise Unavailable()
        assert key not in self.held, "a lock is not taken twice"
        self.taken.append(key)
        self.held.add(key)
        try:
            yield
        finally:
            self.held.discard(key)
