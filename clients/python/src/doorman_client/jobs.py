"""`doorman.jobs` and `doorman.events`: jobs an app sends to other apps, and events it publishes to the apps subscribed,
each delivered to the receiver's endpoint by doorman."""

import builtins
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from doorman_client.errors import DoormanError
from doorman_client.paths import MOST_CHANGES, listed, segment, several
from doorman_client.transport import AppCalls, json_of

Spend = str | tuple[str, int] | Mapping[str, int] | Iterable[str | tuple[str, int]]
"""Credits to take from the sender's balances for each job: a balance's name (one credit), a name and an amount
(`("events:acme", 5)`), a mapping of names to amounts, or a list of names and pairs. A name given twice spends
once, as `credits.take` takes it; given with two amounts, it is a `ValueError`."""


@dataclass(frozen=True)
class Sent:
    """What a send queued.

    Attributes:
        id: The job's delivery ID for one app sent to; for a list, the ID of each app's job, in the order named, each
            app once. `deliveries.get` reads it.
        charged: The credits taken from each balance, `{name: amount}`; empty when nothing was spent.
    """

    id: str | list[str]
    charged: dict[str, int]


class Jobs:
    """Jobs this app sends, as `doorman.jobs`. A job goes only to an app whose definition accepts its name from this
    app, at the endpoint it names; doorman posts it there, trying again for a while when the app does not answer.

    Example:
        ```python
        job = await doorman.jobs.send("shop", "print-label", {"order": order.id}, key=f"label:{order.id}")
        ...
        status = await doorman.deliveries.get(job.id)
        ```

    doorman allows each app 600 sends a minute, each app sent to counting once.
    """

    def __init__(self, calls: AppCalls):
        self._calls = calls

    async def send(
        self,
        to: str | Iterable[str],
        name: str,
        payload: object = None,
        *,
        max_wait: int | None = None,
        spend: Spend | None = None,
        key: str | None = None,
    ) -> Sent:
        """Sends the job `name` with `payload` to the app `to`, or one job to each app of a list (up to 100).

        Args:
            to: The app, or a list of apps, each named once.
            name: The job's name, as the receiver's definition accepts it.
            payload: Any JSON value, at most 64 KiB once encoded; `None` sends `null`. Never shown in an error.
            max_wait: Seconds the job may wait to be delivered, 1 to 604,800; 7 days when left out. A job not
                delivered by then is `expired`.
            spend: Credits to take from this app's balances for each job (see `Spend`), all or none.
            key: Makes the send safe to repeat: the same key again within a day queues and charges nothing more, and
                gets the first send's answer.

        Raises `DoormanError`: 404 when an app does not exist or does not accept this job from this app (doorman does
        not say which), 402 when a balance in `spend` is short (with `retry_after` when it will refill), 413 for a
        payload too large, 429 when the receiver has too many jobs waiting; with no status, when `key` was already
        used within the last day for a send to other apps, which then queued nothing new.
        """
        targets = _targets(to)
        if not isinstance(name, str):
            raise ValueError("Give the job's name as text.")
        body = {"to": to if isinstance(to, str) else list(targets), "name": name} | _message(payload, max_wait, spend, key)
        answer = json_of(await self._calls.call("POST", "/jobs", json=body))
        ids, charged = answer.get("ids"), answer.get("charged")
        if not isinstance(ids, dict) or not all(isinstance(each, str) for each in ids.values()) or not isinstance(charged, dict):
            raise DoormanError(None, "doorman did not answer with a job for every app named.")
        if key is not None and set(ids) != set(targets):
            raise DoormanError(None, "This key was already used within the last day for a send to other apps; nothing new was queued.")
        if not all(target in ids for target in targets):
            raise DoormanError(None, "doorman did not answer with a job for every app named.")
        return Sent([ids[target] for target in targets] if several(to) else ids[to], dict(charged))


@dataclass(frozen=True)
class Published:
    """What a publish queued: the copies made and the subscribers skipped.

    Attributes:
        id: The publication's ID; `deliveries.list(publication=id)` lists its copies, each with the subscriber it
            went to.
        copies: The copies made, one for each subscriber that may hear the event.
        skipped: How many subscribers were left out because their queue was full; each skip is written to the
            publisher's and the subscriber's logs, in a line that names the subscriber, within about 30 seconds of
            the publish. Nothing is kept for them to receive later.
        charged: The credits taken from each balance, `{name: amount}`; empty when nothing was spent, and always
            empty when no copy was made.
    """

    id: str
    copies: int
    skipped: int
    charged: dict[str, int]


@dataclass(frozen=True)
class Subscription:
    """One of this app's subscriptions.

    Attributes:
        event: The event, written `<publisher>.<event>`.
        endpoint: The endpoint of this app's definition its copies go to.
    """

    event: str
    endpoint: str


class Events:
    """Events this app publishes and those it subscribes to, as `doorman.events`. An event is published by the app
    whose definition lists it in `publishes`, with the apps that may hear it; an app hears it once it subscribes, at
    one of its own endpoints, and gets only what is published afterwards.

    Example:
        ```python
        published = await doorman.events.publish("order-shipped", {"order": order.id}, key=f"shipped:{order.id}")
        await doorman.events.subscribe("billing.invoice-paid", endpoint="billing")
        ```

    A publish counts as one send of the app's 600 a minute. Subscribing and unsubscribing count one call for each event
    named; an app holds at most 200 subscriptions.
    """

    def __init__(self, calls: AppCalls):
        self._calls = calls

    async def publish(
        self,
        event: str,
        payload: object = None,
        *,
        max_wait: int | None = None,
        spend: Spend | None = None,
        key: str | None = None,
    ) -> Published:
        """Publishes this app's event `event` with `payload`: one copy for each app subscribed that may hear it.

        Args:
            event: The event's name, as this app's definition lists it in `publishes` (without the app's name).
            payload: Any JSON value, at most 64 KiB once encoded; `None` sends `null`. Never shown in an error.
            max_wait: Seconds each copy may wait to be delivered, 1 to 604,800; 7 days when left out.
            spend: Credits to take from this app's balances, once for the publish and not for each copy (see `Spend`);
                nothing is taken when no copy is made.
            key: Makes the publish safe to repeat: the same key again within a day queues and charges nothing more,
                and gets the first publish's answer.

        A subscriber whose queue is full is skipped, not refused: see `Published.skipped`.

        Raises `DoormanError`: 422 when this app's definition does not publish `event`, 402 when a balance in `spend`
        is short (with `retry_after` when it will refill), 413 for a payload too large.
        """
        path = f"/events/{segment(event, 'event')}"
        answer = json_of(await self._calls.call("POST", path, json=_message(payload, max_wait, spend, key)))
        id, copies, skipped, charged = (answer.get(field) for field in ("id", "copies", "skipped", "charged"))
        if not isinstance(id, str) or not _count(copies) or not _count(skipped) or not isinstance(charged, dict):
            raise DoormanError(None, "doorman did not answer with a publication.")
        return Published(id, copies, skipped, dict(charged))

    async def subscribe(self, event: str | Iterable[str], *, endpoint: str) -> None:
        """Subscribes this app to `event`, or to each event of a list (up to 100), at `endpoint`: each or none.
        Subscribing again does nothing; with another endpoint it moves the subscription.

        Args:
            event: An event, or a list, each written `<publisher>.<event>` and named once.
            endpoint: One of the endpoints this app's definition declares.

        Raises `DoormanError`: 404 when an event does not exist or its publisher does not let this app hear it
        (doorman does not say which), 422 when the endpoint is not one this app declares or the app would hold more
        than 200 subscriptions.
        """
        events = _events(event)
        if not isinstance(endpoint, str):
            raise ValueError("Give the endpoint's name as text.")
        await self._calls.call("PUT", "/subscriptions", json={"events": builtins.list(events), "endpoint": endpoint})

    async def unsubscribe(self, event: str | Iterable[str]) -> None:
        """Ends this app's subscription to `event`, or to each event of a list (up to 100); one it does not hold is
        already ended. Copies still waiting for this app are cancelled."""
        await self._calls.call("POST", "/subscriptions/remove", json={"events": builtins.list(_events(event))})

    async def subscriptions(self) -> builtins.list[Subscription]:
        """This app's subscriptions, by publisher and event."""
        rows = json_of(await self._calls.call("GET", "/subscriptions")).get("subscriptions")
        if not isinstance(rows, builtins.list) or not all(_subscription(row) for row in rows):
            raise DoormanError(None, "doorman did not answer with a list of subscriptions.")
        return [Subscription(row["event"], row["endpoint"]) for row in rows]


def _message(payload: object, max_wait: int | None, spend: object, key: str | None) -> dict[str, object]:
    """What a send and a publish carry: the payload always, `None` as `null`, and the rest only when given."""
    try:
        json.dumps(payload, allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError("The payload must be a JSON value: text, numbers, true, false, None, lists and dicts.") from None
    body: dict[str, object] = {"payload": payload}
    if max_wait is not None:
        body["max_wait"] = max_wait
    if spend is not None:
        body["spend"] = _spent(spend)
    if key is not None:
        body["key"] = key
    return body


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _subscription(row: object) -> bool:
    return isinstance(row, dict) and isinstance(row.get("event"), str) and isinstance(row.get("endpoint"), str)


def _events(event: object) -> tuple[str, ...]:
    """One event, or the events of a list each once in the order given: 1 to 100, each as text. One goes as a list
    of one."""
    events = tuple(dict.fromkeys(listed(event, "event"))) if several(event) else (event,)
    if not all(isinstance(each, str) for each in events):
        raise ValueError("Give each event as text.")
    if not 1 <= len(events) <= MOST_CHANGES:
        raise ValueError(f"Name 1 to {MOST_CHANGES} events at a time.")
    return events


def _targets(to: object) -> tuple[str, ...]:
    """One app, or the apps of a list each once in the order given: 1 to 100, each as text."""
    targets = tuple(dict.fromkeys(listed(to, "app"))) if several(to) else (to,)
    if not all(isinstance(target, str) for target in targets):
        raise ValueError("Give each app as text.")
    if not 1 <= len(targets) <= MOST_CHANGES:
        raise ValueError(f"Send to 1 to {MOST_CHANGES} apps at a time.")
    return targets


def _spent(spend: object) -> dict[str, int]:
    """`spend` as doorman takes it: `{name: amount}`."""
    if isinstance(spend, Mapping):
        pairs = list(spend.items())
    elif isinstance(spend, str) or _pair(spend):
        pairs = [_one(spend)]
    else:
        pairs = [_one(each) for each in listed(spend, "balance to spend from")]
    spent: dict[str, int] = {}
    for balance, amount in pairs:
        if not isinstance(balance, str) or not isinstance(amount, int) or isinstance(amount, bool):
            raise ValueError("Spend whole numbers of credits from balances named as text.")
        if spent.setdefault(balance, amount) != amount:
            raise ValueError(f"A balance to spend from is given two amounts: {balance}.")
    return spent


def _pair(value: object) -> bool:
    return isinstance(value, tuple) and len(value) == 2 and isinstance(value[0], str) and not isinstance(value[1], str)


def _one(value: object) -> tuple[object, object]:
    if isinstance(value, str):
        return value, 1
    if _pair(value):
        return value
    raise ValueError('Spend a balance by its name, or by its name and an amount: "labels" or ("labels", 5).')
