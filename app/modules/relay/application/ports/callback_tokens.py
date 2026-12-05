from typing import Protocol


class CallbackTokens(Protocol):
    def token_for(self, receiver: str) -> str | None:
        """A token whose audience is `receiver`, for the callbacks posted to it; None when Keycloak gives none. Never
        written to a log, an error or a `repr`."""
        ...
