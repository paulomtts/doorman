from typing import Protocol

from app.modules.relay.domain.delivery import Subscription


class Subscriptions(Protocol):
    """Each app's subscriptions to the events other apps publish: one for an app and an event."""

    def put(self, subscriber: str, events: tuple[tuple[str, str], ...], endpoint: str) -> None:
        """Subscribes `subscriber` to each `(publisher, event)` at its endpoint `endpoint`, all or none, in one
        transaction: one it holds already is moved to `endpoint`, or left as it is. Raises TooManySubscriptions,
        writing none, when the subscriber would then hold more than `MOST_SUBSCRIPTIONS`; the count is exact however
        many of its calls run at once. Raises Unavailable when the database fails, and on no other database error."""
        ...

    def remove(self, subscriber: str, publisher: str, event: str) -> None:
        """Ends that subscription; one that does not exist is ended already."""
        ...

    def of(self, subscriber: str) -> tuple[Subscription, ...]:
        """The subscriber's own subscriptions, by publisher and event."""
        ...

    def to(self, publisher: str, event: str) -> tuple[Subscription, ...]:
        """Every subscription to the event, by subscriber."""
        ...

    def get(self, subscriber: str, publisher: str, event: str) -> Subscription | None:
        """That subscription as it is now, or None when there is none."""
        ...
