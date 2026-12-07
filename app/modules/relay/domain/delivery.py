import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from app.modules.relay.domain.errors import DeliveriesInvalid, PayloadTooLarge, SendInvalid, SubscriptionInvalid
from app.modules.relay.domain.peer import Peer
from app.modules.relay.domain.published import MOST_EVENTS, MOST_IDS, MOST_TARGETS
from app.modules.relay.domain.values import DeliveryId, PublicationId

PENDING, DELIVERING, DELIVERED, FAILED, EXPIRED, CANCELLED = "pending", "delivering", "delivered", "failed", "expired", "cancelled"
STATUSES = (PENDING, DELIVERING, DELIVERED, FAILED, EXPIRED, CANCELLED)
JOB, EVENT = "job", "event"
MOST_ATTEMPTS, RETRY_WAITS, LEASE = 6, (10, 60, 300, 1800, 7200), 60
"""Attempts a delivery gets; the seconds waited after each failed one but the last; how long one attempt holds it."""
LONGEST_WAIT, MOST_PAYLOAD, LONGEST_KEY = 604_800, 64 * 1024, 100
"""Seconds a delivery may wait; bytes of an encoded payload; characters of a key."""
MOST_FROM_ONE, MOST_WAITING, MOST_IN_FLIGHT, MOST_A_PAGE = 1000, 10_000, 4, 100
"""Pending for one receiver from one sender, and in all; attempts in flight to one receiver; deliveries listed a page."""
MOST_SUBSCRIPTIONS = 200
"""Subscriptions one app holds."""
RECEIVERS_A_ROUND = 100
"""Receivers a claim lists to visit, oldest first, until its room is used."""
PACE_WAIT = 60
"""Seconds a delivery short of its receiver's pace waits when the balance would never hold a credit by itself."""
TOKEN_WAIT = 60
"""Seconds a receiver's due deliveries wait when Keycloak refuses a callback token for it, so it leaves the receivers
due and does not come first in every round."""
LONGEST_ROUND = 5
"""Seconds after a claim round began that it visits no further receiver and hands out what it claimed."""
LEASE_LEFT = 15
"""Seconds of its lease an attempt must still have to be made, once it is read that the delivery is still allowed: the
longest attempt, a name looked up in 3 seconds and a post of 10, and time to write its result."""
MOST_LINES_KEPT, LINES_A_STEP = 10_000, 500
"""Lines kept for a dispatcher to write, past which the oldest are dropped unwritten; lines a dispatcher takes at a
time."""
LONGEST_ID = 100
"""Characters of an ID a caller names."""
MOST_SPENT, LONGEST_BALANCE, MOST_CREDITS = 100, 200, 10**12
"""Balances one send spends from; characters of a balance's name; credits spent from one."""
NAME = re.compile(r"[a-z][a-z0-9-]{0,39}")
"""A job's or an event's name."""
APP_NAME = re.compile(r"[a-z][a-z0-9-]{1,39}")
"""An app's name, as registration allows it."""
SUBSCRIBED_EVENT = re.compile(r"([a-z][a-z0-9-]{1,39})\.([a-z][a-z0-9-]{0,39})")
"""An event as a subscriber names it: the publisher's name, a dot, the event's name."""
JOB_NAME_RULE = "A job's name is a lowercase letter, then up to 39 lowercase letters, digits or hyphens."
EVENT_NAME_RULE = "An event's name is a lowercase letter, then up to 39 lowercase letters, digits or hyphens."


@dataclass(frozen=True)
class Waiting:
    """A delivery as it is queued and as it is taken to be sent. Its payload, JSON text, is never shown."""

    id: DeliveryId
    kind: str
    sender: str
    receiver: str
    name: str
    payload: str = field(repr=False)
    expires_at: int
    """Epoch seconds after which it is expired rather than sent."""


@dataclass(frozen=True)
class Subscription:
    """An event another app publishes, the app subscribed to it, and the endpoint of its own the copies go to. The
    order of the fields is held by the `no-twins` check: in the order of `SubscriptionRow`'s columns (subscriber first)
    it would be reported as that row written twice, so do not reorder them to match it."""

    publisher: str
    event: str
    subscriber: str
    endpoint: str
    """The name of one of the subscriber's endpoints, read at each attempt."""


@dataclass(frozen=True)
class Skip:
    """The subscribers one publish left out because their queue was full."""

    publication: PublicationId
    publisher: str
    event: str
    subscribers: tuple[str, ...]


@dataclass(frozen=True)
class Record:
    """What is known of a delivery, its payload aside."""

    id: DeliveryId
    kind: str
    sender: str
    receiver: str
    name: str
    status: str
    attempts: int
    http_status: int | None
    """The status of the last attempt's answer; None before any, or when none came back."""
    publication: PublicationId | None
    """For an event's copy, the publish it came from; None for a job."""


class DeliveryRules:
    """What a send may ask, and where a delivery goes after an attempt fails."""

    @staticmethod
    def after_failure(attempts: int, now: int) -> tuple[str, int | None]:
        """After failed attempt number `attempts`: pending again, due once its wait has passed, or failed for good after
        the last one."""
        if attempts >= MOST_ATTEMPTS:
            return FAILED, None
        return PENDING, now + RETRY_WAITS[max(attempts, 1) - 1]

    @staticmethod
    def endpoint(kind: str, name: str, sender: Peer | None, receiver: Peer | None, subscription: Subscription | None) -> str | None:
        """Where a delivery goes now, read at every claim, at every sweep and again just before every post: None when
        its sender is gone or disabled, or its receiver is gone. A job goes where the receiver takes it from the
        sender, if it still does. An event's copy goes to the endpoint of the receiver's subscription to the sender's
        event, while there is one, the endpoint is still declared and the publisher still lets the receiver hear the
        event."""
        if sender is None or sender.disabled or receiver is None:
            return None
        if kind == JOB:
            return receiver.takes(name, sender.name)
        if kind != EVENT or subscription is None:
            return None
        if (subscription.subscriber, subscription.publisher, subscription.event) != (receiver.name, sender.name, name):
            return None
        if not sender.lets_hear(name, receiver.name) or receiver.address(subscription.endpoint) is None:
            return None
        return subscription.endpoint

    @staticmethod
    def body(job: Waiting, attempt: int) -> str:
        """The JSON text posted for an attempt. The payload goes in as the text that was sent, never read and written
        again, so the receiver gets exactly that value."""
        fields = {"id": job.id, "kind": job.kind, "sender": job.sender, "name": job.name}
        head = json.dumps(fields, ensure_ascii=False, separators=(",", ":"))[:-1]
        return f'{head},"payload":{job.payload},"attempt":{attempt}}}'

    @staticmethod
    def check_send(name: str, payload: str, max_wait: int | None, key: str | None) -> int:
        """The seconds the job may wait: `max_wait`, 1 to `LONGEST_WAIT`, or `LONGEST_WAIT` when left out. The name
        follows `NAME`; a key, if any, is 1 to `LONGEST_KEY` characters with no control or surrogate characters; the
        payload is JSON text of at most `MOST_PAYLOAD` bytes once encoded as UTF-8. No refusal repeats the payload."""
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise SendInvalid(JOB_NAME_RULE)
        return DeliveryRules._check_message(payload, max_wait, key)

    @staticmethod
    def check_publish(event: str, payload: str, max_wait: int | None, key: str | None) -> int:
        """As `check_send`, for a publish of the publisher's own event, named as `NAME` says."""
        if not isinstance(event, str) or not NAME.fullmatch(event):
            raise SendInvalid(EVENT_NAME_RULE)
        return DeliveryRules._check_message(payload, max_wait, key)

    @staticmethod
    def check_event(event: str) -> tuple[str, str]:
        """The publisher and the event of an event a subscriber names, written `<publisher>.<event>`: an app's name as
        registration allows it, a dot, and an event's name as `NAME` says."""
        found = SUBSCRIBED_EVENT.fullmatch(event) if isinstance(event, str) else None
        if found is None:
            raise SubscriptionInvalid("An event is written <publisher>.<event>: an app's name, a dot, then the event's name.")
        return found.group(1), found.group(2)

    @staticmethod
    def check_events(events: Sequence[str]) -> tuple[tuple[str, str], ...]:
        """1 to `MOST_EVENTS` events, each as `check_event` reads it, each once, in the order first named."""
        if isinstance(events, str) or not 1 <= len(events) <= MOST_EVENTS:
            raise SubscriptionInvalid(f"Name 1 to {MOST_EVENTS} events at a time.")
        return tuple(dict.fromkeys(DeliveryRules.check_event(event) for event in events))

    @staticmethod
    def _check_message(payload: str, max_wait: int | None, key: str | None) -> int:
        """What a send and a publish share: the wait, the key and the payload."""
        if max_wait is not None and not DeliveryRules._whole(max_wait, 1, LONGEST_WAIT):
            raise SendInvalid(f"max_wait is a whole number of seconds from 1 to {LONGEST_WAIT}.")
        if key is not None and not DeliveryRules._text(key, LONGEST_KEY):
            raise SendInvalid(f"A key is 1 to {LONGEST_KEY} characters, with no control or surrogate characters.")
        DeliveryRules._check_payload(payload)
        return LONGEST_WAIT if max_wait is None else max_wait

    @staticmethod
    def check_targets(to: Sequence[str]) -> tuple[str, ...]:
        """1 to `MOST_TARGETS` apps, each by a name registration allows; each named once, in the order first named."""
        if isinstance(to, str) or not 1 <= len(to) <= MOST_TARGETS:
            raise SendInvalid(f"Send to 1 to {MOST_TARGETS} apps.")
        if not all(isinstance(app, str) and APP_NAME.fullmatch(app) for app in to):
            raise SendInvalid("An app's name is a lowercase letter, then 1 to 39 lowercase letters, digits or hyphens.")
        return tuple(dict.fromkeys(to))

    @staticmethod
    def check_spend(spend: Mapping[str, int]) -> None:
        """Up to `MOST_SPENT` balances by name, each 1 to `LONGEST_BALANCE` characters with no control or surrogate
        characters, and a whole number of credits from 1 to `MOST_CREDITS` from each."""
        if not isinstance(spend, Mapping) or len(spend) > MOST_SPENT:
            raise SendInvalid(f"Spend from at most {MOST_SPENT} balances.")
        if not all(DeliveryRules._text(name, LONGEST_BALANCE) for name in spend):
            raise SendInvalid(f"A balance's name is 1 to {LONGEST_BALANCE} characters, with no control or surrogate characters.")
        if not all(DeliveryRules._whole(amount, 1, MOST_CREDITS) for amount in spend.values()):
            raise SendInvalid(f"Each amount must be a whole number from 1 to {MOST_CREDITS}.")

    @staticmethod
    def check_ids(ids: Sequence[str]) -> tuple[str, ...]:
        """1 to `MOST_IDS` IDs, each named once, in the order first named."""
        if isinstance(ids, str) or not 1 <= len(ids) <= MOST_IDS:
            raise DeliveriesInvalid(f"Name 1 to {MOST_IDS} deliveries at a time.")
        for id in ids:
            DeliveryRules._check_id(id)
        return tuple(dict.fromkeys(ids))

    @staticmethod
    def check_page(status: str | None, publication: str | None, after: str | None) -> None:
        """A status, if any, one of `STATUSES`; a publication and an ID to list after, if any, as IDs are."""
        if status is not None and status not in STATUSES:
            raise DeliveriesInvalid(f"A status is {', '.join(STATUSES[:-1])} or {STATUSES[-1]}.")
        for id in (publication, after):
            if id is not None:
                DeliveryRules._check_id(id)

    @staticmethod
    def _check_id(id: str) -> None:
        if not DeliveryRules._text(id, LONGEST_ID):
            raise DeliveriesInvalid(f"A delivery's ID is 1 to {LONGEST_ID} characters, with no control or surrogate characters.")

    @staticmethod
    def _check_payload(payload: str) -> None:
        """Measured as its UTF-8 bytes, which text that cannot be encoded (a lone surrogate) has none of. Python reads
        `NaN` and `Infinity`, which JSON does not hold, so the value is written again as strict JSON to refuse them."""
        refused = SendInvalid("The payload must be a JSON value whose text is valid UTF-8.")
        if not isinstance(payload, str):
            raise refused
        try:
            size = len(payload.encode())
        except UnicodeEncodeError:
            raise refused from None
        if size > MOST_PAYLOAD:
            raise PayloadTooLarge()
        try:
            json.dumps(json.loads(payload), allow_nan=False)
        except ValueError, RecursionError:
            raise refused from None

    @staticmethod
    def _whole(value: int, least: int, most: int) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and least <= value <= most

    @staticmethod
    def _text(text: str, longest: int) -> bool:
        """1 to `longest` characters, none a control character or a lone surrogate, which no UTF-8 text can hold."""
        return isinstance(text, str) and 1 <= len(text) <= longest and not any(unicodedata.category(c) in ("Cc", "Cs") for c in text)
