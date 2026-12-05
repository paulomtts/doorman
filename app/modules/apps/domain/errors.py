from app.kernel.errors import DomainError


class InvalidDefinition(DomainError):
    reason = "The app definition is not valid."


class NameTaken(DomainError):
    reason = "That app name is already taken."


class TokenRejected(DomainError):
    reason = "The registration token is invalid, used, expired, or issued for another name."


class AppMissing(DomainError):
    reason = "The app does not exist."


class StillInUse(DomainError):
    reason = "Something being removed is still in use."


class CallerRefused(DomainError):
    reason = "The caller is not allowed."


class TooManyRequests(DomainError):
    reason = "Too many requests."

    def __init__(self, retry_after: int):
        super().__init__()
        self.retry_after = retry_after
