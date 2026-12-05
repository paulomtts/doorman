from app.kernel.errors import DomainError


class SendInvalid(DomainError):
    reason = "The send is not valid."


class DeliveriesInvalid(DomainError):
    reason = "The request about deliveries is not valid."


class PayloadTooLarge(DomainError):
    reason = "A payload is at most 64 KiB (65,536 bytes) once encoded."


class NoSuchTarget(DomainError):
    """One answer for an app that does not exist, that does not take the job, or does not take it from this sender:
    a sender cannot tell them apart."""

    reason = "No such app, or it does not accept this from you."


class NoSuchDelivery(DomainError):
    """One answer for an ID never given and for one another app sent."""

    reason = "No such delivery."


class SenderRefused(DomainError):
    reason = "The app is disabled, or its token was issued before its last cut-off."


class QueueFull(DomainError):
    reason = "The receiver has 10,000 deliveries waiting, or 1,000 from this sender."


class CreditsShort(DomainError):
    """A balance named in `spend` holds less than the send would take: nothing was taken and nothing queued."""

    reason = "A balance to spend from is short."

    def __init__(self, retry_after: int | None):
        super().__init__()
        self.retry_after = retry_after
