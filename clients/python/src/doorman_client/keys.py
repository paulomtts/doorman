"""Checking a person's access token, and doorman's callback token: Keycloak's signing keys, kept and refreshed, and the
claims each has."""

import logging
import time

import httpx
import jwt

from doorman_client.errors import DoormanError, NoAccess, Unauthenticated
from doorman_client.logs import current_user
from doorman_client.principal import Principal
from doorman_client.transport import Connection

KEY_REFETCH_SECONDS = 30
NO_KEYS_RETRY_SECONDS = 5
KEY_MAX_AGE_SECONDS = 600
MEMBER = "member"
CALLBACKS = "doorman-callbacks"
"""The client doorman calls apps back as."""
logger = logging.getLogger("doorman_client")


class Keys:
    """Verifies tokens for one app. Keys are fetched again for an unknown key ID, and when old so that a withdrawn key
    stops working; never more than twice a minute, even when fetching fails, so forged tokens cannot flood Keycloak.
    The issuer is the one given, else what the realm publishes, which is right when the realm is reached by an inner
    address while tokens name the public one."""

    def __init__(self, connection: Connection, client_id: str, issuer: str | None):
        self._connection, self._client_id, self._issuer = connection, client_id, issuer
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched = self._asked = float("-inf")

    async def verify(self, token: str) -> Principal:
        """The person `token` speaks for; `Unauthenticated` or `NoAccess` otherwise."""
        current_user.set(None)
        claims = await self._decode(token, ["exp", "iss", "aud", "sub"])
        if claims is None:
            raise Unauthenticated()
        if claims.get("typ") != "Bearer" or claims.get("azp") != self._client_id:
            raise Unauthenticated("Only an access token issued to this app is accepted.")
        roles = frozenset(claims.get("resource_access", {}).get(self._client_id, {}).get("roles", []))
        if MEMBER not in roles:
            raise NoAccess()
        current_user.set(claims["sub"])
        return Principal(claims["sub"], roles, claims)

    async def callback(self, token: str) -> None:
        """Passes only a token Keycloak issued to `doorman-callbacks` for this app alone: RS256 by the realm's keys, its
        issuer, unexpired, `aud` exactly this app (the text, or a list of only it), `azp` `doorman-callbacks` and `typ`
        `Bearer`. Anything else is `Unauthenticated`, which neither holds nor chains the token."""
        claims = await self._decode(token, ["exp", "iss", "aud"])
        if claims is None:
            raise Unauthenticated("The callback token is not valid.")
        if claims.get("aud") not in (self._client_id, [self._client_id]):
            raise Unauthenticated("The callback token is not for this app alone.")
        if claims.get("azp") != CALLBACKS or claims.get("typ") != "Bearer":
            raise Unauthenticated("The callback token was not issued to doorman for callbacks.")

    async def _decode(self, token: str, required: list[str]) -> dict | None:
        """The claims of a token signed RS256 by the realm's keys, from its issuer, unexpired, whose audience includes
        this app, with every claim in `required`; `None` for anything else, whatever the token holds. Nothing is
        raised from here, so no error can chain the token."""
        try:
            key = await self._key(jwt.get_unverified_header(token).get("kid"))
            return jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self._issuer or self._connection.realm_url,
                audience=self._client_id,
                options={"require": required},
            )
        except (jwt.PyJWTError, DoormanError, KeyError, TypeError, ValueError):
            return None

    async def issuer(self) -> str:
        """The issuer: the one given, else what the realm publishes, asked once. Browser-facing addresses start here."""
        if self._issuer is None:
            response = await self._connection.send("GET", f"{self._connection.realm_url}/.well-known/openid-configuration")
            try:
                published = response.json().get("issuer") if response.status_code == 200 else None
            except (ValueError, AttributeError):
                published = None
            if not isinstance(published, str):
                raise DoormanError(response.status_code, "Keycloak did not say which issuer its realm has.")
            self._issuer = published
        return self._issuer

    async def _key(self, kid: str | None) -> jwt.PyJWK:
        async with self._connection.lock():
            now = time.monotonic()
            wanted = kid not in self._keys or now - self._fetched >= KEY_MAX_AGE_SECONDS
            pause = KEY_REFETCH_SECONDS if self._keys else NO_KEYS_RETRY_SECONDS
            if wanted and now - self._asked >= pause:
                self._asked = now
                await self._fetch()
        return self._keys[kid]

    async def _fetch(self) -> None:
        """Keys already held stay in use when Keycloak cannot be asked for newer ones."""
        realm = self._connection.realm_url
        try:
            if self._issuer is None:
                published = await self._connection.send("GET", f"{realm}/.well-known/openid-configuration")
                if published.status_code == 200 and isinstance(issuer := published.json().get("issuer"), str):
                    self._issuer = issuer
            response = await self._connection.send("GET", f"{realm}/protocol/openid-connect/certs")
            response.raise_for_status()
            listed = [key for key in response.json()["keys"] if key.get("use", "sig") == "sig" and key.get("kty") == "RSA"]
            self._keys = {key["kid"]: jwt.PyJWK(key) for key in listed}
            self._fetched = time.monotonic()
        except (DoormanError, httpx.HTTPError, jwt.PyJWTError, KeyError, TypeError, ValueError, AttributeError) as error:
            logger.warning("the signing keys could not be fetched: %s", type(error).__name__)
