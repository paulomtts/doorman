import asyncio
import logging
import time
from dataclasses import dataclass

import httpx
import jwt

from doorman_client.logs import current_user

KEY_REFETCH_SECONDS = 30
NO_KEYS_RETRY_SECONDS = 5
KEY_MAX_AGE_SECONDS = 600
MEMBER = "member"
logger = logging.getLogger("doorman_client")


class Unauthenticated(Exception):
    """The token is not a valid access token for this app."""


class NoAccess(Exception):
    """The token is valid, but its person is not a member of this app."""


@dataclass(frozen=True)
class Principal:
    user_id: str
    roles: frozenset[str]
    claims: dict


class Doorman:
    def __init__(
        self,
        realm_url: str,
        doorman_url: str,
        client_id: str,
        client_secret: str,
        *,
        issuer: str | None = None,
        http: httpx.AsyncClient | None = None,
    ):
        """`issuer` is only needed when the app reaches Keycloak by another address than the one in tokens."""
        realm_url = realm_url.rstrip("/")
        self._issuer = issuer or realm_url
        self._certs_url = f"{realm_url}/protocol/openid-connect/certs"
        self._token_url = f"{realm_url}/protocol/openid-connect/token"
        self._doorman_url = doorman_url.rstrip("/")
        self._client_id, self._client_secret = client_id, client_secret
        self._http = http or httpx.AsyncClient(timeout=5)
        self._keys: dict[str, jwt.PyJWK] = {}
        self._keys_fetched = self._keys_asked = float("-inf")
        self._key_lock = asyncio.Lock()
        self._token = ""
        self._token_expires = 0.0

    async def verify(self, token: str) -> Principal:
        """Refuses a token that was not issued to this app, and a person who is not its member. Neither can be turned off."""
        current_user.set(None)
        try:
            key = await self._key(jwt.get_unverified_header(token).get("kid"))
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self._issuer,
                audience=self._client_id,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except (jwt.PyJWTError, httpx.HTTPError, KeyError, ValueError) as error:
            raise Unauthenticated("The token is not valid.") from error
        if claims.get("typ") != "Bearer" or claims.get("azp") != self._client_id:
            raise Unauthenticated("Only an access token issued to this app is accepted.")
        roles = frozenset(claims.get("resource_access", {}).get(self._client_id, {}).get("roles", []))
        if MEMBER not in roles:
            raise NoAccess("This person has no role in this app.")
        current_user.set(claims["sub"])
        return Principal(claims["sub"], roles, claims)

    async def can(self, user_id: str, permission: str, resource_type: str, resource_id: str) -> bool:
        """Anything but a clear yes is no: an error or a timeout never grants access."""
        body = {"user_id": user_id, "permission": permission, "resource_type": resource_type, "resource_id": resource_id}
        try:
            response = await self._http.post(f"{self._doorman_url}/check", json=body, headers=await self._authorization())
            if response.status_code == 401:
                self._token_expires = 0.0
                response = await self._http.post(f"{self._doorman_url}/check", json=body, headers=await self._authorization())
            if response.status_code == 200:
                return response.json().get("allowed") is True
            logger.warning("permission check failed with status %s: %s", response.status_code, response.text[:300])
        except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError) as error:
            logger.warning("permission check failed: %s", type(error).__name__)
        return False

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _key(self, kid: str | None) -> jwt.PyJWK:
        """Keys are refetched for an unknown ID, and when old so that a withdrawn key stops working; never more than twice
        a minute, even when fetching fails, so forged tokens cannot flood Keycloak."""
        async with self._key_lock:
            now = time.monotonic()
            wanted = kid not in self._keys or now - self._keys_fetched >= KEY_MAX_AGE_SECONDS
            pause = KEY_REFETCH_SECONDS if self._keys else NO_KEYS_RETRY_SECONDS
            if wanted and now - self._keys_asked >= pause:
                self._keys_asked = now
                await self._fetch_keys()
        return self._keys[kid]

    async def _fetch_keys(self) -> None:
        """Keys already held stay in use when Keycloak cannot be asked for newer ones."""
        try:
            response = await self._http.get(self._certs_url)
            response.raise_for_status()
            published = [key for key in response.json()["keys"] if key.get("use", "sig") == "sig" and key.get("kty") == "RSA"]
            self._keys = {key["kid"]: jwt.PyJWK(key) for key in published}
            self._keys_fetched = time.monotonic()
        except (httpx.HTTPError, jwt.PyJWTError, KeyError, TypeError, ValueError, AttributeError) as error:
            logger.warning("the signing keys could not be fetched: %s", type(error).__name__)

    async def _authorization(self) -> dict[str, str]:
        if time.monotonic() >= self._token_expires:
            form = {"grant_type": "client_credentials", "client_id": self._client_id, "client_secret": self._client_secret}
            response = await self._http.post(self._token_url, data=form)
            response.raise_for_status()
            body = response.json()
            self._token = body["access_token"]
            self._token_expires = time.monotonic() + body["expires_in"] - 30
        return {"Authorization": f"Bearer {self._token}"}
