"""`doorman.jobs`: jobs an app sends to other apps, each delivered to the receiver's endpoint by doorman."""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from doorman_client.errors import DoormanError
from doorman_client.paths import MOST_CHANGES, listed, several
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
        payload too large, 429 when the receiver has too many jobs waiting.
        """
        targets = _targets(to)
        if not isinstance(name, str):
            raise ValueError("Give the job's name as text.")
        try:
            json.dumps(payload, allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError("The payload must be a JSON value: text, numbers, true, false, None, lists and dicts.") from None
        body: dict[str, object] = {"to": to if isinstance(to, str) else list(targets), "name": name, "payload": payload}
        if max_wait is not None:
            body["max_wait"] = max_wait
        if spend is not None:
            body["spend"] = _spent(spend)
        if key is not None:
            body["key"] = key
        answer = json_of(await self._calls.call("POST", "/jobs", json=body))
        ids, charged = answer.get("ids"), answer.get("charged")
        if not isinstance(ids, dict) or not all(isinstance(ids.get(target), str) for target in targets) or not isinstance(charged, dict):
            raise DoormanError(None, "doorman did not answer with a job for every app named.")
        return Sent([ids[target] for target in targets] if several(to) else ids[to], dict(charged))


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
