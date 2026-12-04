class DomainError(Exception):
    """The base of every module's errors. `reason` is safe to show the caller."""

    reason = "The request could not be completed."

    def __init__(self, reason: str | None = None):
        if reason:
            self.reason = reason
        super().__init__(self.reason)


class Unavailable(DomainError):
    """A system this one depends on did not answer."""

    reason = "A dependency is unavailable."
