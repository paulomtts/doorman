import contextlib
from urllib.parse import parse_qs

import httpx
import pytest

from app.kernel.errors import Unavailable
from app.modules.relay.adapters.keycloak_callback_tokens import KeycloakCallbackTokens
from app.platform import callbacks
from app.platform.callbacks import CallbackTokenClient

SECRET = "s3cret-callbacks"
TOKEN_URL = "http://keycloak:8080/realms/doorman/protocol/openid-connect/token"


def keycloak(answers=None, error=None, asked=None):
    """Answers each token request with the next of `answers`, a status and a body, or raises `error`."""
    answers = list(answers if answers is not None else [(200, {"access_token": "token-1", "expires_in": 300})])

    def handle(request):
        if asked is not None:
            asked.append(request)
        if error is not None:
            raise error
        status, body = answers.pop(0) if len(answers) > 1 else answers[0]
        return httpx.Response(status, json=body) if isinstance(body, dict) else httpx.Response(status, text=body)

    return httpx.Client(transport=httpx.MockTransport(handle), trust_env=False)


def tokens(http, secret=SECRET):
    return KeycloakCallbackTokens(CallbackTokenClient(http, "http://keycloak:8080", "doorman", secret))


def test_a_token_is_asked_for_as_doorman_callbacks_with_the_receiver_s_scope():
    asked = []
    assert tokens(keycloak(asked=asked)).token_for("shop") == "token-1"
    (request,) = asked
    assert (request.method, str(request.url)) == ("POST", TOKEN_URL)
    assert parse_qs(request.content.decode()) == {
        "grant_type": ["client_credentials"],
        "client_id": ["doorman-callbacks"],
        "client_secret": [SECRET],
        "scope": ["callback-shop"],
    }


def test_the_wait_for_a_token_is_short():
    asked = []
    tokens(keycloak(asked=asked)).token_for("shop")
    assert asked[0].extensions["timeout"] == {"connect": 3.0, "read": 3.0, "write": 3.0, "pool": 3.0}


def test_a_token_is_kept_for_its_receiver_until_a_minute_before_it_ends(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(callbacks.time, "monotonic", lambda: clock[0])
    asked = []
    answers = [(200, {"access_token": f"token-{n}", "expires_in": 300}) for n in range(1, 5)]
    client = tokens(keycloak(answers, asked=asked))
    first = client.token_for("shop")
    clock[0] += 239
    again = client.token_for("shop")
    other = client.token_for("crm")
    clock[0] += 1
    renewed = client.token_for("shop")
    assert (first, again, other, renewed) == ("token-1", "token-1", "token-2", "token-3")
    assert [parse_qs(request.content.decode())["scope"] for request in asked] == [["callback-shop"], ["callback-crm"], ["callback-shop"]]


@pytest.mark.parametrize(
    "http, secret",
    [
        pytest.param(keycloak(), None, id="no secret: the API process asks for none"),
        pytest.param(keycloak([(400, {"error": "invalid_scope"})]), SECRET, id="the receiver has no callback scope"),
        pytest.param(keycloak([(401, {"error": "unauthorized_client"})]), SECRET, id="the secret is refused"),
        pytest.param(keycloak([(200, {"expires_in": 300})]), SECRET, id="an answer with no token"),
        pytest.param(keycloak([(200, {"access_token": "", "expires_in": 300})]), SECRET, id="an empty token"),
        pytest.param(keycloak([(200, {"access_token": "t", "expires_in": "soon"})]), SECRET, id="a lifetime that is not a number"),
        pytest.param(keycloak([(200, "<html>")]), SECRET, id="an answer that is not JSON"),
    ],
)
def test_a_token_keycloak_refuses_is_none(http, secret):
    assert tokens(http, secret).token_for("shop") is None


@pytest.mark.parametrize(
    "http",
    [
        pytest.param(keycloak([(503, "down")]), id="Keycloak fails"),
        pytest.param(keycloak([(429, "slow down")]), id="Keycloak asks to slow down"),
        pytest.param(keycloak(error=httpx.ConnectError("refused")), id="Keycloak is down"),
        pytest.param(keycloak(error=httpx.ReadTimeout("slow")), id="Keycloak is slow"),
    ],
)
def test_keycloak_that_does_not_answer_is_unavailable(http):
    with pytest.raises(Unavailable):
        tokens(http).token_for("shop")


def test_a_client_that_takes_proxy_settings_from_the_environment_is_refused_when_it_holds_the_secret():
    with pytest.raises(ValueError, match="must not take settings from the environment"):
        CallbackTokenClient(httpx.Client(), "http://keycloak:8080", "doorman", SECRET)
    CallbackTokenClient(httpx.Client(), "http://keycloak:8080", "doorman", None)


def test_no_secret_asks_nothing():
    asked = []
    tokens(keycloak(asked=asked), None).token_for("shop")
    assert asked == []


def test_a_token_that_was_refused_is_asked_for_again_next_time():
    asked = []
    client = tokens(keycloak([(400, {"error": "invalid_scope"}), (200, {"access_token": "token-1", "expires_in": 300})], asked=asked))
    assert (client.token_for("shop"), client.token_for("shop"), len(asked)) == (None, "token-1", 2)


def test_neither_the_secret_nor_a_token_shows_in_a_log_or_a_repr(caplog):
    client = CallbackTokenClient(keycloak([(200, {"access_token": "token-1", "expires_in": 300})]), "http://k", "r", SECRET)
    client.token("shop")
    for http in (keycloak([(503, "token-1")]), keycloak(error=httpx.ConnectError(SECRET)), keycloak([(400, SECRET)])):
        with contextlib.suppress(Unavailable):
            tokens(http).token_for("crm")
    assert SECRET not in caplog.text + repr(client) and "token-1" not in caplog.text + repr(client)
