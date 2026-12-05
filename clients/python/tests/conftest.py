"""Keycloak and doorman as the SDK sees them, answered in memory."""

import json
import os
import time
from dataclasses import dataclass, field

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from doorman_client import Definition, Doorman, Operator

REALM = "https://id.example.com/realms/doorman"
DOORMAN = "https://doorman.example.com"
SECRET = "app-secret-value-1234"
PASSWORD = "operator-password-5678"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k1", "use": "sig"}
USER = "6f1c2b9e-0d3a-4c55-9a51-3b8f8d2c7e10"
OTHER_USER = "0b5d7c1a-9e2f-4a3b-8c6d-1e2f3a4b5c6d"
DEFINITION = Definition(
    name="billing",
    redirect_uris=["https://billing.example.com/callback"],
    resources={"invoice": ["view", "edit"]},
    roles={"viewer": ["invoice:view"], "editor": ["invoice:view", "invoice:edit"]},
)


def a_token(key=KEY, kid="k1", **changes) -> str:
    claims = {
        "sub": USER,
        "iss": REALM,
        "aud": ["billing", "doorman-api"],
        "azp": "billing",
        "typ": "Bearer",
        "exp": time.time() + 60,
        "resource_access": {"billing": {"roles": ["member"]}},
    } | changes
    return jwt.encode({name: value for name, value in claims.items() if value is not None}, key, algorithm="RS256", headers={"kid": kid})


@dataclass
class Sent:
    method: str
    path: str
    """As sent on the wire, percent-encoding kept."""
    query: str
    body: bytes
    headers: httpx.Headers

    @property
    def json(self) -> object:
        return json.loads(self.body)

    @property
    def form(self) -> dict[str, str]:
        return dict(httpx.QueryParams(self.body.decode()))


@dataclass
class Server:
    """Answers by method and path; an answer is a response, a list of responses taken in turn, or a callable."""

    answers: dict[tuple[str, str], object] = field(default_factory=dict)
    sent: list[Sent] = field(default_factory=list)
    issued: int = 0
    expires_in: int = 300

    def on(self, method: str, path: str, answer: object) -> None:
        self.answers[(method, path)] = answer

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def to_doorman(self) -> list[Sent]:
        return [request for request in self.sent if request.path.startswith("/") and not request.path.startswith("/realms/")]

    def to_keycloak(self, ending: str) -> list[Sent]:
        return [request for request in self.sent if request.path.endswith(ending)]

    def handle(self, request: httpx.Request) -> httpx.Response:
        raw = request.url.raw_path.decode()
        path, _, query = raw.partition("?")
        self.sent.append(Sent(request.method, path, query, request.read(), request.headers))
        answer = self.answers.get((request.method, path))
        if answer is None:
            return self.default(request.method, path)
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if callable(answer):
            return answer(request)
        return answer

    def default(self, method: str, path: str) -> httpx.Response:
        if path.endswith("/protocol/openid-connect/token"):
            self.issued += 1
            return httpx.Response(200, json={"access_token": f"app-token-{self.issued}", "expires_in": self.expires_in})
        if path.endswith("/protocol/openid-connect/certs"):
            return httpx.Response(200, json={"keys": [JWK]})
        if path.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json={"issuer": REALM})
        return httpx.Response(204) if method in ("PUT", "DELETE") else httpx.Response(200, json={})


@pytest.fixture(autouse=True)
def no_settings_from_outside(monkeypatch, tmp_path):
    """Each test starts in an empty folder with no doorman setting in the environment, and no real waiting."""
    for name in [name for name in os.environ if name.startswith("DOORMAN_")]:
        monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def server() -> Server:
    return Server()


@pytest.fixture
def no_wait(monkeypatch) -> list[float]:
    """Waits are recorded instead of slept."""
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("doorman_client.transport.asyncio.sleep", wait)
    return waits


@pytest.fixture
def doorman(server, no_wait) -> Doorman:
    return Doorman(DEFINITION, client_secret=SECRET, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())


@pytest.fixture
def operator(server) -> Operator:
    return Operator("ops", PASSWORD, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())
