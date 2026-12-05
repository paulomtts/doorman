from collections.abc import Sequence

from app.modules.relay.application.ports.peers import Peers
from app.modules.relay.application.ports.subscriptions import Subscriptions
from app.modules.relay.contract import SubscriptionView
from app.modules.relay.domain.delivery import DeliveryRules
from app.modules.relay.domain.errors import NoSuchTarget, SenderRefused, SubscriptionInvalid
from app.modules.relay.domain.peer import Peer


class SubscriptionService:
    """The events an app subscribes to, at which of its endpoints, and its unsubscribing; each call checked before a
    subscription is touched."""

    def __init__(self, peers: Peers, subscriptions: Subscriptions):
        self._peers, self._subscriptions = peers, subscriptions

    def subscribe(self, app: str, events: Sequence[str], endpoint: str, issued_at: int) -> None:
        """Subscribes `app` to each event at its endpoint `endpoint`, or to none: each publisher must exist, publish the
        event and let `app` hear it, and the endpoint must be one `app` declares. Each publisher is read once."""
        named = DeliveryRules.check_events(events)
        subscriber = self._current(app, issued_at)
        if not isinstance(endpoint, str) or subscriber.address(endpoint) is None:
            raise SubscriptionInvalid("The endpoint is not one the app's definition declares.")
        publishers = {publisher: self._peers.get(publisher) for publisher in dict.fromkeys(publisher for publisher, _ in named)}
        for publisher, event in named:
            peer = publishers[publisher]
            if peer is None or not peer.lets_hear(event, app):
                raise NoSuchTarget()
        self._subscriptions.put(app, named, endpoint)

    def unsubscribe(self, app: str, events: Sequence[str], issued_at: int) -> None:
        """Ends `app`'s subscription to each event; one it did not hold is ended already."""
        named = DeliveryRules.check_events(events)
        self._current(app, issued_at)
        for publisher, event in named:
            self._subscriptions.remove(app, publisher, event)

    def list(self, app: str) -> tuple[SubscriptionView, ...]:
        return tuple(SubscriptionView(f"{held.publisher}.{held.event}", held.endpoint) for held in self._subscriptions.of(app))

    def _current(self, app: str, issued_at: int) -> Peer:
        """The caller, enabled and on a token issued after its last cut-off."""
        peer = self._peers.get(app)
        if peer is None:
            raise SenderRefused()
        peer.require_current(issued_at)
        return peer
