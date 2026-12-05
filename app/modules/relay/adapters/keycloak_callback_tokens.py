from app.kernel.errors import Unavailable
from app.platform.callbacks import CallbackTokenClient


class KeycloakCallbackTokens:
    """Callback tokens from Keycloak. A Keycloak that is down or slow gives no token, so a claim takes nothing that
    round and tries again the next."""

    def __init__(self, client: CallbackTokenClient):
        self._client = client

    def token_for(self, receiver: str) -> str | None:
        try:
            return self._client.token(receiver)
        except Unavailable:
            return None
