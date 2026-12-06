from typing import Protocol


class CallbackTokens(Protocol):
    def token_for(self, receiver: str) -> str | None:
        """A token whose audience is `receiver`, for the callbacks posted to it; None when Keycloak refuses one (the
        receiver has no callback scope, or it gives an answer that holds no token). Raises `Unavailable` when Keycloak
        does not answer in time or fails. Never written to a log, an error or a `repr`."""
        ...
