import uuid
from collections.abc import Mapping, Sequence

from app.kernel.time import Clock
from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.application.ports.peers import Peers
from app.modules.relay.application.ports.queue import Accepted, Publication, Queue
from app.modules.relay.application.ports.subscriptions import Subscriptions
from app.modules.relay.contract import DeliveryView
from app.modules.relay.domain.delivery import EVENT, JOB, MOST_A_PAGE, DeliveryRules, Record, Waiting
from app.modules.relay.domain.errors import NoSuchDelivery, NoSuchTarget, NotPublished, SenderRefused
from app.modules.relay.domain.values import DeliveryId, PublicationId


class SendingService:
    """Jobs an app sends and events it publishes, and what it reads, lists and cancels of the deliveries it sent; each
    call checked before the queue is touched."""

    def __init__(self, peers: Peers, queue: Queue, subscriptions: Subscriptions, outcomes: Outcomes, clock: Clock):
        self._peers, self._queue, self._subscriptions, self._outcomes, self._clock = peers, queue, subscriptions, outcomes, clock

    def send(
        self,
        app: str,
        to: Sequence[str],
        name: str,
        payload: str,
        max_wait: int | None,
        spend: Mapping[str, int],
        key: str | None,
        issued_at: int,
    ) -> Accepted:
        """One job for each app named, each of which must take `name` from `app`. A key the sender used in the last 24
        hours gets that send's answer before anything else is read, even if consent changed since. The sender is read
        again just before the jobs are queued, so one disabled or cut off since its token was checked sends nothing."""
        targets = DeliveryRules.check_targets(to)
        wait = DeliveryRules.check_send(name, payload, max_wait, key)
        DeliveryRules.check_spend(spend)
        now = self._now()
        if key is not None and (answer := self._queue.answered(app, key, now)) is not None:
            return answer
        for target in targets:
            peer = self._peers.get(target)
            if peer is None or peer.takes(name, app) is None:
                raise NoSuchTarget()
        sender = self._peers.get(app)
        if sender is None:
            raise SenderRefused()
        sender.require_current(issued_at)
        jobs = tuple(Waiting(DeliveryId(uuid.uuid4().hex), JOB, app, target, name, payload, now + wait) for target in targets)
        return self._queue.accept(jobs, key, dict(spend), now)

    def publish(
        self,
        app: str,
        event: str,
        payload: str,
        max_wait: int | None,
        spend: Mapping[str, int],
        key: str | None,
        issued_at: int,
    ) -> Publication:
        """One copy of the event for each app subscribed to it that the publisher still lets hear it, at an endpoint it
        still declares; a subscriber the publisher no longer lists is passed over before its app is read. A subscriber
        whose queue is full is left out, and those left out are said once, in one call, in the logs of the publisher
        and of each. A key the publisher used in the last 24 hours gets that publish's answer before anything else is
        read, and says nothing again. The publisher must be current and its definition must publish the event."""
        wait = DeliveryRules.check_publish(event, payload, max_wait, key)
        DeliveryRules.check_spend(spend)
        now = self._now()
        if key is not None and (answer := self._queue.published(app, key, now)) is not None:
            return answer
        publisher = self._peers.get(app)
        if publisher is None:
            raise SenderRefused()
        publisher.require_current(issued_at)
        if event not in publisher.publishes:
            raise NotPublished()
        copies = tuple(
            Waiting(DeliveryId(uuid.uuid4().hex), EVENT, app, held.subscriber, event, payload, now + wait)
            for held in self._subscriptions.to(app, event)
            if publisher.lets_hear(event, held.subscriber)
            and DeliveryRules.endpoint(EVENT, event, publisher, self._peers.get(held.subscriber), held) is not None
        )
        id = PublicationId(uuid.uuid4().hex)
        publication = self._queue.publish(id, app, event, copies, key, dict(spend), now)
        if publication.id == id and publication.full:
            self._outcomes.skipped(id, app, publication.full, event)
        return publication

    def read(self, app: str, ids: Sequence[str]) -> tuple[DeliveryView, ...]:
        """Each delivery named, once, in the order named; NoSuchDelivery when one is not among those `app` sent."""
        named = DeliveryRules.check_ids(ids)
        found = {record.id: record for record in self._queue.get(app, named)}
        if any(id not in found for id in named):
            raise NoSuchDelivery()
        return tuple(self._view(found[id]) for id in named)

    def list(
        self, app: str, status: str | None, publication: str | None, after: str | None
    ) -> tuple[tuple[DeliveryView, ...], DeliveryId | None]:
        """A page of `MOST_A_PAGE` deliveries `app` sent, and the ID to list after for the next one; None on the last."""
        DeliveryRules.check_page(status, publication, after)
        found = self._queue.page(app, status, publication, after)
        page = found[:MOST_A_PAGE]
        return tuple(self._view(record) for record in page), page[-1].id if len(found) > MOST_A_PAGE else None

    def cancel(self, app: str, ids: Sequence[str]) -> tuple[DeliveryId, ...]:
        """Cancels those named that `app` sent and that still wait, recording them all at once; returns their IDs."""
        cancelled = tuple(self._queue.cancel(app, DeliveryRules.check_ids(ids), self._now()))
        if cancelled:
            self._outcomes.cancelled(cancelled)
        return tuple(record.id for record in cancelled)

    def _view(self, record: Record) -> DeliveryView:
        return DeliveryView(
            record.id, record.kind, record.receiver, record.name, record.status, record.attempts, record.http_status, record.publication
        )

    def _now(self) -> int:
        """Epoch seconds."""
        return int(self._clock.now().timestamp())
