"""The service's own check of a token, with the real decoder and keys made here."""

import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.kernel.errors import Unavailable
from app.modules.apps.adapters.jwt_token_verifier import JwtTokenVerifier
from app.platform.tokens import TokenDecoder

ISSUER, AUDIENCE = "https://id.example.com/realms/doorman", "doorman-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k1", "use": "sig"}


def a_token(key=KEY, **changes):
    claims = {"sub": "s", "azp": "billing", "iss": ISSUER, "aud": [AUDIENCE], "exp": time.time() + 60, "iat": time.time()} | changes
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256", headers={"kid": "k1"})


@pytest.fixture
def verifier(monkeypatch):
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [JWK]})
    return JwtTokenVerifier(TokenDecoder("https://id.example.com/certs", ISSUER, AUDIENCE))


def test_our_token_names_its_caller(verifier):
    caller = verifier.verify(a_token())
    assert (caller.subject, caller.client_id) == ("s", "billing")


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(a_token(aud=["billing"]), id="not made for this service"),
        pytest.param(a_token(iss="https://evil.example.com"), id="from another issuer"),
        pytest.param(a_token(exp=time.time() - 1), id="expired"),
        pytest.param(a_token(exp=None), id="without an expiry"),
        pytest.param(a_token(iat=None), id="without the time it was issued"),
        pytest.param(a_token(key=OTHER_KEY), id="signed with another key"),
        pytest.param("junk", id="not a token"),
    ],
)
def test_any_other_token_has_no_caller(verifier, token):
    assert verifier.verify(token) is None


def test_keys_that_cannot_be_fetched_are_not_a_refusal(monkeypatch):
    def down(self):
        raise jwt.PyJWKClientConnectionError("down")

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", down)
    with pytest.raises(Unavailable):
        JwtTokenVerifier(TokenDecoder("https://id.example.com/certs", ISSUER, AUDIENCE)).verify(a_token())
