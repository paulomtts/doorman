import logging

import jwt

from app.kernel.errors import Unavailable

logger = logging.getLogger(__name__)


class TokenDecoder:
    """Verifies a signed access token against the realm's published keys."""

    def __init__(self, jwks_url: str, issuer: str, audience: str):
        self._keys = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300)
        self._issuer, self._audience = issuer, audience

    def decode(self, token: str) -> dict | None:
        """The token's claims, or None when it is not a valid token for this audience."""
        try:
            key = self._keys.get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                issuer=self._issuer,
                audience=self._audience,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWKClientConnectionError as error:
            logger.warning("The signing keys could not be fetched: %s", error)
            raise Unavailable("The signing keys could not be fetched.") from error
        except jwt.PyJWTError:
            return None
