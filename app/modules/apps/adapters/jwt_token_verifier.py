from app.modules.apps.application.ports.token_verifier import Caller
from app.platform.tokens import TokenDecoder


class JwtTokenVerifier:
    def __init__(self, decoder: TokenDecoder):
        self._decoder = decoder

    def verify(self, token: str) -> Caller | None:
        claims = self._decoder.decode(token)
        if claims is None or "azp" not in claims:
            return None
        roles = claims.get("realm_access", {}).get("roles", [])
        return Caller(claims["sub"], claims["azp"], frozenset(roles), int(claims.get("iat", 0)))
