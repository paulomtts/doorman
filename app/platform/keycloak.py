import logging
import time
from collections.abc import Mapping

import httpx

from app.kernel.errors import Unavailable

logger = logging.getLogger(__name__)


class KeycloakAdmin:
    """The admin REST API of one realm, signed in with this service's own client credentials."""

    def __init__(self, http: httpx.Client, base_url: str, realm: str, client_id: str, secret: str):
        self._http = http
        self._token_url = f"{base_url}/realms/{realm}/protocol/openid-connect/token"
        self._admin_url = f"{base_url}/admin/realms/{realm}"
        self._credentials = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": secret}
        self._token = ""
        self._expires = 0.0

    def request(
        self, method: str, path: str, *, json: object = None, params: Mapping[str, str | int] | None = None, accept: tuple[int, ...] = ()
    ) -> httpx.Response:
        """Returns a successful response, or one whose status is in `accept`; anything else is `Unavailable`."""
        try:
            response = self._http.request(
                method, self._admin_url + path, json=json, params=params, headers={"Authorization": f"Bearer {self._access_token()}"}
            )
        except httpx.HTTPError as error:
            logger.warning("Keycloak did not answer %s %s: %s", method, path, type(error).__name__)
            raise Unavailable("Keycloak did not answer.") from error
        if response.is_success or response.status_code in accept:
            return response
        if response.status_code == 401:
            self._expires = 0.0
        logger.warning("Keycloak answered %s to %s %s", response.status_code, method, path)
        raise Unavailable(f"Keycloak answered {response.status_code} to {method} {path}.")

    def _access_token(self) -> str:
        if time.monotonic() < self._expires:
            return self._token
        response = self._http.post(self._token_url, data=self._credentials)
        if not response.is_success:
            logger.warning("Keycloak refused this service's credentials with %s", response.status_code)
            raise Unavailable(f"Keycloak refused this service's credentials with {response.status_code}.")
        body = response.json()
        self._token = body["access_token"]
        self._expires = time.monotonic() + body["expires_in"] - 30
        return self._token
