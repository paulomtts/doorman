from app.kernel.errors import Unavailable
from app.modules.relay.application.services.dispatch_service import DispatchService
from app.modules.relay.application.services.sending_service import SendingService
from app.modules.relay.contract import (
    Busy,
    CancelDeliveries,
    CancelDeliveriesResult,
    Cancelled,
    ClaimDeliveries,
    ClaimDeliveriesResult,
    Claimed,
    DeliverAttempt,
    DeliverAttemptResult,
    Delivered,
    DeliveriesListed,
    DeliveriesRead,
    Failed,
    Full,
    ListDeliveries,
    ListDeliveriesResult,
    Lost,
    ReadDeliveries,
    ReadDeliveriesResult,
    Refused,
    Rejected,
    Retrying,
    SendJobs,
    SendJobsResult,
    Sent,
    Short,
    SweepQueue,
    SweepQueueResult,
    Swept,
    TooLarge,
    Unknown,
    Unreachable,
)
from app.modules.relay.domain.delivery import DELIVERED, FAILED
from app.modules.relay.domain.errors import (
    CreditsShort,
    DeliveriesInvalid,
    NoSuchDelivery,
    NoSuchTarget,
    PayloadTooLarge,
    QueueFull,
    SenderRefused,
    SendInvalid,
)


class RelayController:
    def __init__(self, sending: SendingService, dispatch: DispatchService):
        self._sending, self._dispatch = sending, dispatch

    def send(self, command: SendJobs) -> SendJobsResult:
        try:
            accepted = self._sending.send(
                command.app, command.to, command.name, command.payload, command.max_wait, command.spend, command.key, command.issued_at
            )
        except SendInvalid as error:
            return Rejected(error.reason)
        except PayloadTooLarge:
            return TooLarge()
        except NoSuchTarget:
            return Unknown()
        except SenderRefused:
            return Refused()
        except QueueFull:
            return Full()
        except CreditsShort as error:
            return Short(error.retry_after)
        except Unavailable:
            return Unreachable()
        return Sent(accepted.ids, accepted.charged)

    def read(self, command: ReadDeliveries) -> ReadDeliveriesResult:
        try:
            deliveries = self._sending.read(command.app, command.ids)
        except DeliveriesInvalid as error:
            return Rejected(error.reason)
        except NoSuchDelivery:
            return Unknown()
        except Unavailable:
            return Unreachable()
        return DeliveriesRead(deliveries)

    def list(self, command: ListDeliveries) -> ListDeliveriesResult:
        try:
            deliveries, following = self._sending.list(command.app, command.status, command.publication, command.after)
        except DeliveriesInvalid as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return DeliveriesListed(deliveries, following)

    def cancel(self, command: CancelDeliveries) -> CancelDeliveriesResult:
        try:
            ids = self._sending.cancel(command.app, command.ids)
        except DeliveriesInvalid as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Cancelled(ids)

    def claim(self, command: ClaimDeliveries) -> ClaimDeliveriesResult:
        try:
            attempts = self._dispatch.claim(command.room)
        except Unavailable:
            return Unreachable()
        return Claimed(attempts)

    def deliver(self, command: DeliverAttempt) -> DeliverAttemptResult:
        try:
            record = self._dispatch.deliver(command.attempt)
        except Unavailable:
            return Unreachable()
        if record is None:
            return Lost()
        return Delivered() if record.status == DELIVERED else Failed() if record.status == FAILED else Retrying()

    def sweep(self, command: SweepQueue) -> SweepQueueResult:
        try:
            swept = self._dispatch.sweep()
        except Unavailable:
            return Unreachable()
        return Busy() if swept is None else Swept(*swept)
