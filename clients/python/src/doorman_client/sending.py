"""`doorman.logs`: log lines sent to doorman's `POST /logs` from code, for apps without an Alloy of their own."""

from collections.abc import Iterable, Iterator

from doorman_client.logs import LogLine
from doorman_client.transport import AppCalls
from doorman_client.wire import push_request, snappy

MOST_A_BATCH = 1024 * 1024
"""Bytes of lines in one push; doorman takes two mebibytes unpacked."""
MOST_LINES = 10_000
OVERHEAD = 32
"""Bytes each line adds around its text, more than its date and framing need."""
HEADERS = {"Content-Type": "application/x-protobuf", "Content-Encoding": "snappy"}


class Logs:
    """Sends log lines on the app's own token. doorman stores them under the app's name, with the `service` and
    `container` given here, and drops any other label."""

    def __init__(self, calls: AppCalls):
        self._calls = calls

    async def send(self, lines: Iterable[str | LogLine], *, service: str | None = None, container: str | None = None) -> None:
        """Sends `lines`, in batches of at most a mebibyte, one after another; a refused batch raises `DoormanError`
        and the batches after it are not sent.

        Example:
            ```python
            await doorman.logs.send(["invoice 7 paid", LogLine("late line", at=then)], service="billing-worker")
            ```

        `service` and `container` must be plain names (letters, digits, `.`, `_`, `-`). doorman allows 300 pushes a
        minute and 60 MiB of lines a minute for each app.
        """
        labels = {name: value for name, value in (("service", service), ("container", container)) if value}
        for batch in _batches(LogLine(line) if isinstance(line, str) else line for line in lines):
            await self._calls.call("POST", "/logs", content=snappy(push_request(batch, labels)), headers=HEADERS)


def _batches(lines: Iterable[LogLine]) -> Iterator[list[LogLine]]:
    batch, size = [], 0
    for line in lines:
        cost = len(line.text.encode()) + OVERHEAD
        if batch and (size + cost > MOST_A_BATCH or len(batch) == MOST_LINES):
            yield batch
            batch, size = [], 0
        batch.append(line)
        size += cost
    if batch:
        yield batch
