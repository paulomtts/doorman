from app.platform.callbacks import CallbackTokenClient, TokenRefused


class KeycloakCallbackTokens:
    """Callback tokens from Keycloak. A token Keycloak refuses is None, so the receiver's deliveries wait; a Keycloak
    that is down, slow or failing raises `Unavailable`, so a claim round asks it no more that round."""

    def __init__(self, client: CallbackTokenClient):
        self._client = client

    def token_for(self, receiver: str) -> str | None:
        try:
            return self._client.token(receiver)
        except TokenRefused:
            return None
