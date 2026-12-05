from app.kernel.errors import Unavailable
from app.modules.relay.application.services.sending_service import SendingService
from app.modules.relay.contract import (
    CancelDeliveries,
    CancelDeliveriesResult,
    Cancelled,
    DeliveriesListed,
    DeliveriesRead,
    Full,
    ListDeliveries,
    ListDeliveriesResult,
    ReadDeliveries,
    ReadDeliveriesResult,
    Refused,
    Rejected,
    SendJobs,
    SendJobsResult,
    Sent,
    Short,
    TooLarge,
    Unknown,
    Unreachable,
)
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
    def __init__(self, sending: SendingService):
        self._sending = sending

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
