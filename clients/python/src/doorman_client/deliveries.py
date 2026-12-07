"""Deliveries: what doorman delivers to an app, a job sent to it or an event it subscribed to, checked as it arrives;
and what became of the deliveries the app sent."""

import builtins
import json
from collections.abc import AsyncIterator, Iterable, Mapping
from dataclasses import dataclass, field
from typing import overload

from doorman_client.errors import DoormanError, Unauthenticated
from doorman_client.keys import Keys
from doorman_client.paths import MOST_CHANGES, listed, segment, several
from doorman_client.transport import AppCalls, json_of

TEXT_FIELDS = ("id", "kind", "sender", "name")
KINDS = ("job", "event")
REFUSED = "This is not a delivery from doorman."


@dataclass(frozen=True)
class Delivery:
    """One delivery, as doorman sent it.

    Attributes:
        id: The delivery's ID. A delivery may arrive more than once, always with the same ID: an app that must not act
            twice compares it.
        kind: `job` or `event`.
        sender: The app that sent the job or published the event.
        name: The job's name, or the event's.
        payload: The JSON value the sender sent. Never shown by `repr`.
        attempt: Which attempt this is, from 1.
    """

    id: str
    kind: str
    sender: str
    name: str
    payload: object = field(repr=False)
    attempt: int


@dataclass(frozen=True)
class DeliveryStatus:
    """What became of a delivery this app sent, as of the moment it was read.

    Attributes:
        id: The delivery's ID, as `jobs.send` answered it.
        kind: `job`, or `event` for a copy of an event.
        to: The app it goes to.
        name: The job's name, or the event's.
        status: `pending` (waiting for its turn, a retry or its receiver), `delivering` (an attempt in flight),
            `delivered`, `failed` (every attempt failed), `expired` (it waited longer than `max_wait`) or
            `cancelled`. The last four are final.
        attempts: The attempts made so far, up to 6.
        http_status: The status the last attempt was answered with; `None` before any, or when none came back.
        publication: For an event's copy, the publish it came from; `None` for a job.
    """

    id: str
    kind: str
    to: str
    name: str
    status: str
    attempts: int
    http_status: int | None
    publication: str | None


class Deliveries:
    """Deliveries, as `doorman.deliveries`: those doorman makes to this app, checked with `verify`, and those this app
    sent, read with `get` and `list` and cancelled with `cancel`. An app sees only the deliveries it sent."""

    def __init__(self, keys: Keys, calls: AppCalls):
        self._keys, self._calls = keys, calls

    @overload
    async def get(self, id: str) -> DeliveryStatus: ...
    @overload
    async def get(self, id: Iterable[str]) -> builtins.list[DeliveryStatus]: ...

    async def get(self, id: str | Iterable[str]) -> DeliveryStatus | builtins.list[DeliveryStatus]:
        """The delivery with this ID as of now, or with a list of up to 100, each once in the order named.

        Example:
            ```python
            job = await doorman.jobs.send("shop", "print-label", payload)
            if (await doorman.deliveries.get(job.id)).status == "failed":
                ...
            ```

        An ID that is not one of this app's deliveries raises `DoormanError` with status 404.
        """
        if not several(id):
            row = json_of(await self._calls.call("GET", f"/deliveries/{segment(id, 'delivery ID')}"))
            return _status(row)
        ids = _ids(id)
        rows = json_of(await self._calls.call("POST", "/deliveries/read", json={"ids": list(ids)})).get("deliveries")
        found = [_status(row) for row in rows] if isinstance(rows, list) else []
        if [delivery.id for delivery in found] != list(ids):
            raise DoormanError(None, "doorman did not answer every delivery named.")
        return found

    async def cancel(self, id: str | Iterable[str]) -> builtins.list[str]:
        """Cancels the delivery with this ID, or each of a list of up to 100, if it still waits. Returns the IDs of
        those cancelled: one in flight, already final, or not this app's is not cancelled, and is not an error."""
        answer = json_of(await self._calls.call("POST", "/deliveries/cancel", json={"ids": list(_ids(id))}))
        cancelled = answer.get("cancelled")
        if not isinstance(cancelled, list) or not all(isinstance(each, str) for each in cancelled):
            raise DoormanError(None, "doorman did not answer with the deliveries cancelled.")
        return cancelled

    async def list(self, *, status: str | None = None, publication: str | None = None) -> AsyncIterator[DeliveryStatus]:
        """Every delivery this app sent and doorman still keeps, in ID order, those with this `status`, or copies of
        this `publication`. Every page is fetched in turn.

        Example:
            ```python
            failed = [delivery async for delivery in doorman.deliveries.list(status="failed")]
            ```

        doorman keeps a delivery for 30 days after it is final, and an event's copy until every copy of its publish
        has been final for 30 days.
        """
        params = {name: value for name, value in (("status", status), ("publication", publication)) if value is not None}
        seen: set[str] = set()
        while True:
            page = json_of(await self._calls.call("GET", "/deliveries", params=params))
            rows, after = page.get("deliveries"), page.get("next")
            if not isinstance(rows, list):
                raise DoormanError(None, "doorman did not answer with a page of deliveries.")
            for row in rows:
                yield _status(row)
            if after is None:
                return
            if after in seen:
                raise DoormanError(None, "doorman returned the same page twice; the listing was stopped.")
            seen.add(after)
            params["after"] = after

    async def verify(self, headers: Mapping[str, str], body: bytes | str) -> Delivery:
        """The delivery in a request doorman made to one of the app's endpoints, given the request's headers and its
        raw body, as any web framework gives them.

        Example:
            ```python
            @app.post("/hooks")
            async def hook(request: Request) -> Response:
                delivery = await doorman.deliveries.verify(request.headers, await request.body())
                ...
            ```

        Raises `Unauthenticated` (401) unless the `Authorization` header holds one bearer token Keycloak issued to
        `doorman-callbacks` for this app alone (see `Keys.callback`), and the body is a JSON object with the six fields
        of a `Delivery`. Answer that with a 401. The error never holds the token or the body. The token does not seal
        the body, and can be replayed to this app until it expires (5 minutes): serve the endpoint over HTTPS.
        """
        await self._keys.callback(bearer(headers))
        delivery = read(body)
        if delivery is None:
            raise Unauthenticated(REFUSED)
        return delivery


def bearer(headers: Mapping[str, str]) -> str:
    """The one bearer token in the `Authorization` header, whatever the case of its name and scheme; `Unauthenticated`
    without one, or with the header given twice."""
    try:
        values = [value for name, value in headers.items() if isinstance(name, str) and name.lower() == "authorization"]
    except (AttributeError, TypeError, ValueError):
        values = []
    parts = values[0].split() if len(values) == 1 and isinstance(values[0], str) else []
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise Unauthenticated("A delivery carries one bearer token in its Authorization header.")
    return parts[1]


def read(body: bytes | str) -> Delivery | None:
    """The delivery in the body, or `None` when it is not one; nothing raised here can hold the body."""
    try:
        parsed = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict) or "payload" not in parsed:
        return None
    texts = {name: parsed.get(name) for name in TEXT_FIELDS}
    attempt = parsed.get("attempt")
    if not all(isinstance(text, str) for text in texts.values()) or not isinstance(attempt, int) or isinstance(attempt, bool):
        return None
    if texts["kind"] not in KINDS:
        return None
    return Delivery(**texts, payload=parsed["payload"], attempt=attempt)


def _ids(id: object) -> tuple[str, ...]:
    """One ID, or the IDs of a list each once in the order given: 1 to 100, each as text."""
    ids = tuple(dict.fromkeys(listed(id, "delivery ID"))) if several(id) else (id,)
    if not all(isinstance(each, str) for each in ids):
        raise ValueError("Give each delivery ID as text.")
    if not 1 <= len(ids) <= MOST_CHANGES:
        raise ValueError(f"Name 1 to {MOST_CHANGES} deliveries at a time.")
    return ids


def _status(row: object) -> DeliveryStatus:
    """A delivery as doorman shows it, or a `DoormanError` when the answer is not one."""
    texts = ("id", "kind", "to", "name", "status")
    if (
        not isinstance(row, dict)
        or not all(isinstance(row.get(name), str) for name in texts)
        or not _count(row.get("attempts"))
        or not (row.get("http_status") is None or _count(row.get("http_status")))
        or not (row.get("publication") is None or isinstance(row.get("publication"), str))
    ):
        raise DoormanError(None, "doorman answered with a delivery this SDK cannot read.")
    return DeliveryStatus(*(row[name] for name in texts), row["attempts"], row.get("http_status"), row.get("publication"))


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
