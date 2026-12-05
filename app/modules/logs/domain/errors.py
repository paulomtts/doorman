from app.kernel.errors import DomainError


class BatchInvalid(DomainError):
    reason = "The batch of log lines is not valid."


class BatchTooLarge(DomainError):
    reason = "The batch of log lines is too large."


class DataLimited(DomainError):
    reason = "Too many log lines this minute."

    def __init__(self, retry_after: int):
        super().__init__()
        self.retry_after = retry_after


class SenderRefused(DomainError):
    reason = "The app is disabled, or its token was issued before its last cut-off."
