from dataclasses import replace

from app.kernel.errors import Unavailable
from app.modules.relay.application.ports.queue import Accepted
from app.modules.relay.domain.delivery import CANCELLED, MOST_A_PAGE, MOST_FROM_ONE, MOST_WAITING, PENDING, Record
from app.modules.relay.domain.errors import QueueFull

DAY = 24 * 60 * 60


class FakePeers:
    """The apps the relay can see, by name; any other does not exist."""

    def __init__(self, peers=()):
        self.peers = {peer.name: peer for peer in peers}

    def get(self, name):
        return self.peers.get(name)


class FakeQueue:
    """Deliveries as `{id: Record}`, with each accepted job's `Waiting` in `jobs` and each answer by `(sender, key)` in
    `keys`, with the time it was given. `most_from_one` and `most_waiting` are the caps; `short`, an error, is raised by
    every `accept` as a balance that is short would; `down=True` makes every call raise `Unavailable`."""

    def __init__(self, records=(), down=False, short=None, most_from_one=MOST_FROM_ONE, most_waiting=MOST_WAITING):
        self.rows = {record.id: record for record in records}
        self.jobs, self.keys = {}, {}
        self.down, self.short, self.most_from_one, self.most_waiting = down, short, most_from_one, most_waiting

    def accept(self, jobs, key, spend, now):
        self._answer()
        if key is not None and (jobs[0].sender, key) in self.keys:
            accepted, at = self.keys[jobs[0].sender, key]
            if now - at < DAY:
                return accepted
        for job in jobs:
            waiting = [row for row in self.rows.values() if row.status == PENDING and row.receiver == job.receiver]
            if len(waiting) >= self.most_waiting or sum(row.sender == job.sender for row in waiting) >= self.most_from_one:
                raise QueueFull()
        if self.short is not None:
            raise self.short
        for job in jobs:
            self.jobs[job.id] = job
            self.rows[job.id] = Record(job.id, job.kind, job.sender, job.receiver, job.name, PENDING, 0, None, None)
        accepted = Accepted({job.receiver: job.id for job in jobs}, {})
        if key is not None:
            self.keys[jobs[0].sender, key] = (accepted, now)
        return accepted

    def get(self, sender, ids):
        self._answer()
        return tuple(self.rows[id] for id in dict.fromkeys(ids) if id in self.rows and self.rows[id].sender == sender)

    def page(self, sender, status, publication, after):
        self._answer()
        found = sorted(
            (
                row
                for row in self.rows.values()
                if row.sender == sender
                and (status is None or row.status == status)
                and (publication is None or row.publication == publication)
                and (after is None or row.id > after)
            ),
            key=lambda row: row.id,
        )
        return tuple(found[: MOST_A_PAGE + 1])

    def cancel(self, sender, ids, now):
        self._answer()
        changed = []
        for row in self.get(sender, ids):
            if row.status == PENDING:
                self.rows[row.id] = replace(row, status=CANCELLED)
                changed.append(self.rows[row.id])
        return tuple(changed)

    def _answer(self):
        if self.down:
            raise Unavailable()
