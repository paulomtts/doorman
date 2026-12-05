from dataclasses import dataclass


@dataclass(frozen=True)
class PushLogs:
    app: str
    """The calling app, as its token names it."""
    body: bytes
    """The batch as the shipper sent it."""
    issued_at: int = 0
    """When the caller's token was issued, in epoch seconds: the lines are stored only if that is still after the app's
    cut-off, and the app still enabled, just before they are."""
