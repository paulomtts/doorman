from collections.abc import Mapping
from dataclasses import dataclass

from app.modules.relay.contract.views import Attempt, DeliveryView, SubscriptionView
from app.modules.relay.domain.values import DeliveryId, PublicationId


@dataclass(frozen=True)
class Sent:
    ids: Mapping[str, DeliveryId]
    """The job queued for each app sent to."""
    charged: Mapping[str, int]
    """The credits taken from each balance; empty when none was."""


@dataclass(frozen=True)
class Published:
    id: PublicationId
    """The publication, by which its copies are listed."""
    copies: int
    """Copies queued, one for each subscriber that gets one."""
    skipped: int
    """Subscribers left out because their queue was full: how many, not who. The publisher's log names each."""
    charged: Mapping[str, int]
    """The credits taken from each balance; empty when none was, as when no copy was made."""


@dataclass(frozen=True)
class Subscribed:
    """The app is subscribed to each event named, at the endpoint named."""


@dataclass(frozen=True)
class Unsubscribed:
    """The app is subscribed to none of the events named."""


@dataclass(frozen=True)
class SubscriptionsListed:
    subscriptions: tuple[SubscriptionView, ...]
    """The app's own, by event."""


@dataclass(frozen=True)
class Unknown:
    """No such app, or one that does not take this job from the sender; no such publisher, or one that does not let
    the app hear the event; no such delivery among the sender's. The caller cannot tell which."""


@dataclass(frozen=True)
class Short:
    retry_after: int | None
    """Seconds until the balances would have enough; None when one never will by itself."""


@dataclass(frozen=True)
class Full:
    """A receiver has as many deliveries waiting as it may, in all or from this sender."""


@dataclass(frozen=True)
class TooLarge:
    """The payload is over 64 KiB once encoded."""


@dataclass(frozen=True)
class Rejected:
    reason: str


@dataclass(frozen=True)
class Refused:
    """The caller is disabled, or its token was issued before its last cut-off."""


@dataclass(frozen=True)
class Unreachable:
    pass


@dataclass(frozen=True)
class DeliveriesRead:
    deliveries: tuple[DeliveryView, ...]
    """In the order named, each once."""


@dataclass(frozen=True)
class DeliveriesListed:
    deliveries: tuple[DeliveryView, ...]
    """In ID order."""
    next: DeliveryId | None
    """The ID to list after for the next page; None on the last one."""


@dataclass(frozen=True)
class Cancelled:
    ids: tuple[DeliveryId, ...]
    """Those of the IDs named that were waiting and are now cancelled; any other was not."""


@dataclass(frozen=True)
class Claimed:
    attempts: tuple[Attempt, ...]
    """Each attempt claimed, now in flight on a lease of 60 seconds; to be made at once."""


@dataclass(frozen=True)
class Delivered:
    """The receiver answered 2xx."""


@dataclass(frozen=True)
class Retrying:
    """The attempt failed; the delivery waits for its next one."""


@dataclass(frozen=True)
class Failed:
    """The last attempt failed."""


@dataclass(frozen=True)
class Lost:
    """The attempt's lease ran out before its result came: the delivery was put back or taken again, and the result
    was not written."""


@dataclass(frozen=True)
class Withheld:
    """Read just before the post, the delivery was no longer allowed, or no longer went to the address it was claimed
    for: nothing was posted, and it waits again with this attempt not counted. The next claim or sweep cancels it if
    it is still not allowed."""


@dataclass(frozen=True)
class Swept:
    expired: int
    cancelled: int
    """Pending deliveries whose sender is disabled or gone, or whose consent was withdrawn."""


@dataclass(frozen=True)
class Busy:
    """Another process is sweeping."""


SendJobsResult = Sent | Unknown | Short | Full | TooLarge | Rejected | Refused | Unreachable
ReadDeliveriesResult = DeliveriesRead | Unknown | Rejected | Unreachable
ListDeliveriesResult = DeliveriesListed | Rejected | Unreachable
CancelDeliveriesResult = Cancelled | Rejected | Unreachable
ClaimDeliveriesResult = Claimed | Unreachable
DeliverAttemptResult = Delivered | Retrying | Failed | Withheld | Lost | Unreachable
SweepQueueResult = Swept | Busy | Unreachable
PublishEventResult = Published | Rejected | Short | TooLarge | Refused | Unreachable
SubscribeResult = Subscribed | Unknown | Rejected | Refused | Unreachable
UnsubscribeResult = Unsubscribed | Rejected | Refused | Unreachable
ListSubscriptionsResult = SubscriptionsListed | Unreachable
