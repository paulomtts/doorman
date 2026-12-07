from app.kernel.errors import Unavailable
from app.kernel.logic.refill import refilled, resettled, wait_for
from app.modules.credits.domain.errors import BalanceMissing, OverCapacity, TooManyBalances
from app.modules.credits.domain.published import MOST_A_PAGE, MOST_BALANCES, Answer, Balance


class FakeBalances:
    """Each app's balances as `{(app, name): [amount, capacity, refill, at]}`, with the answers remembered by key. The
    balances it starts with are `(app, Balance)` pairs, last refilled at `at`; `ceiling` is how many one app may hold.
    `down=True` makes every call raise `Unavailable`."""

    def __init__(self, balances=(), at=0, ceiling=MOST_BALANCES, down=False):
        self.rows = {(app, balance.name): [balance.amount, balance.capacity, balance.refill, at] for app, balance in balances}
        self.keys, self.ceiling, self.down = {}, ceiling, down

    def create(self, app, names, capacity, refill, start, now):
        self._answer()
        new = {name for name in names if (app, name) not in self.rows}
        if new and sum(1 for owner, _ in self.rows if owner == app) + len(new) > self.ceiling:
            raise TooManyBalances()
        for name in dict.fromkeys(names):
            if name in new:
                self.rows[app, name] = [capacity if start is None else start, capacity, refill, now]
            else:
                amount, old_capacity, old_refill, at = self.rows[app, name]
                amount, at = resettled(amount, old_capacity, old_refill, at, now, capacity, refill)
                self.rows[app, name] = [amount, capacity, refill, at]

    def move(self, app, kind, amounts, key, now):
        self._answer()
        if key is not None and (app, key) in self.keys:
            return self.keys[app, key]
        rows = self._rows(app, tuple(amounts))
        if kind == "take" and any(amounts[name] > rows[name][1] for name in amounts):
            raise OverCapacity(tuple(name for name in amounts if amounts[name] > rows[name][1]))
        now_held = {name: refilled(amount, capacity, refill, at, now) for name, (amount, capacity, refill, at) in rows.items()}
        if kind == "take" and any(now_held[name][0] < amounts[name] for name in amounts):
            return Answer(False, {name: now_held[name][0] for name in amounts}, self._wait(rows, amounts, now))
        left = {name: self._moved(kind, now_held[name][0], amounts[name], rows[name][1]) for name in amounts}
        for name in amounts:
            self.rows[app, name] = [left[name], rows[name][1], rows[name][2], now_held[name][1]]
        answer = Answer(True, left)
        if key is not None:
            self.keys[app, key] = answer
        return answer

    def read(self, app, names, now):
        self._answer()
        rows = self._rows(app, names)
        return tuple(self._balance(name, rows[name], now) for name in names)

    def page(self, app, prefix, after, now):
        self._answer()
        names = sorted(name for owner, name in self.rows if owner == app and name.startswith(prefix) and (after is None or name > after))
        return tuple(self._balance(name, self.rows[app, name], now) for name in names[: MOST_A_PAGE + 1])

    def delete(self, app, names):
        self._answer()
        for name in names:
            self.rows.pop((app, name), None)

    def _answer(self):
        if self.down:
            raise Unavailable()

    def _rows(self, app, names):
        missing = tuple(name for name in names if (app, name) not in self.rows)
        if missing:
            raise BalanceMissing(missing)
        return {name: self.rows[app, name] for name in names}

    def _balance(self, name, row, now):
        amount, capacity, refill, at = row
        return Balance(name, refilled(amount, capacity, refill, at, now)[0], capacity, refill)

    def _wait(self, rows, amounts, now):
        """The longest wait of the balances that are short, None if one of them never fills enough by itself."""
        waits = []
        for name, (amount, capacity, refill, at) in rows.items():
            if refilled(amount, capacity, refill, at, now)[0] < amounts[name]:
                waits.append(wait_for(amount, amounts[name], capacity, refill, at, now))
        return None if None in waits else max(waits)

    def _moved(self, kind, amount, wanted, capacity):
        """A give stops at capacity; a take (already known to be enough) and a charge subtract, a charge below zero too."""
        return min(amount + wanted, capacity) if kind == "give" else amount - wanted
