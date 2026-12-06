import socket
import time

import httpx
import pytest

from app.modules.relay.adapters.http_callbacks import HttpCallbacks
from app.platform import callbacks
from app.platform.callbacks import Webhooks

URL = "https://shop.example/hooks/jobs?run=1"
BODY = '{"id":"d1","payload":{"name":"ação ✓"}}'.encode()
TOKEN = "callback-token"
PUBLIC = "93.184.216.34"


class StubWebhooks:
    """Resolves every name to `addresses`, and answers every post with `status`, keeping what it was asked."""

    def __init__(self, addresses=(PUBLIC,), allow_local=False, status=204):
        self.addresses, self.allow_local, self.status = tuple(addresses), allow_local, status
        self.resolved, self.posts = [], []

    def resolve(self, host, port):
        self.resolved.append((host, port))
        return self.addresses

    def post(self, url, address, token, body):
        self.posts.append((url, address, token, body))
        return self.status


def test_the_call_goes_to_the_address_that_was_checked():
    webhooks = StubWebhooks()
    assert HttpCallbacks(webhooks).post(URL, TOKEN, BODY) == 204
    assert (webhooks.resolved, webhooks.posts) == ([("shop.example", 443)], [(URL, PUBLIC, TOKEN, BODY)])


def test_the_first_of_several_addresses_is_called_when_every_one_is_on_the_internet():
    webhooks = StubWebhooks(("2606:2800:220:1::1", PUBLIC))
    HttpCallbacks(webhooks).post("https://shop.example:8443/x", TOKEN, BODY)
    assert (webhooks.resolved, webhooks.posts[0][1]) == ([("shop.example", 8443)], "2606:2800:220:1::1")


@pytest.mark.parametrize(
    "address",
    ["10.0.0.5", "127.0.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.1", "224.0.0.1", "240.0.0.1", "::1", "fc00::1", "fe80::1"]
    + ["::ffff:10.0.0.5", "::ffff:127.0.0.1", "64:ff9b::a00:5", "64:ff9b::7f00:1"],
)
def test_a_host_that_resolves_to_an_inner_address_is_not_called(address):
    webhooks = StubWebhooks((address,))
    assert HttpCallbacks(webhooks).post(URL, TOKEN, BODY) is None
    assert webhooks.posts == []


def test_one_inner_address_among_several_refuses_the_call():
    webhooks = StubWebhooks((PUBLIC, "2606:2800:220:1::1", "10.0.0.5"))
    assert HttpCallbacks(webhooks).post(URL, TOKEN, BODY) is None
    assert webhooks.posts == []


def test_a_host_that_does_not_resolve_is_a_failed_attempt():
    webhooks = StubWebhooks(())
    assert HttpCallbacks(webhooks).post(URL, TOKEN, BODY) is None
    assert webhooks.posts == []


def test_plain_http_is_refused_unless_local_callbacks_are_allowed():
    webhooks = StubWebhooks()
    assert HttpCallbacks(webhooks).post("http://shop.example/hooks", TOKEN, BODY) is None
    assert (webhooks.resolved, webhooks.posts) == ([], [])


@pytest.mark.parametrize("url", ["http://doorman:9200/ok", "https://localhost/x", "http://10.0.0.5:8080/x"])
def test_with_local_callbacks_allowed_nothing_is_resolved_or_checked(url):
    webhooks = StubWebhooks(("10.0.0.5",), allow_local=True)
    assert HttpCallbacks(webhooks).post(url, TOKEN, BODY) == 204
    assert (webhooks.resolved, webhooks.posts) == ([], [(url, None, TOKEN, BODY)])


@pytest.mark.parametrize("allow_local", [False, True])
@pytest.mark.parametrize(
    "url",
    [
        pytest.param("https://shop.example:70000/x", id="a port past 65535"),
        pytest.param("https://shop.example:0/x", id="port 0"),
        pytest.param("https://shop.example:x/x", id="a port that is not a number"),
        pytest.param("ftp://shop.example/x", id="another scheme"),
        pytest.param("https:///x", id="no host"),
        pytest.param("shop.example/x", id="no scheme"),
    ],
)
def test_an_address_that_cannot_be_called_is_a_failed_attempt(url, allow_local):
    webhooks = StubWebhooks(allow_local=allow_local)
    assert HttpCallbacks(webhooks).post(url, TOKEN, BODY) is None
    assert (webhooks.resolved, webhooks.posts) == ([], [])


def receiver(status=204, error=None, sent=None, wait=0.0, headers=None, stream=None):
    """A `Webhooks` over a stub transport answering `status`, keeping each request in `sent`."""

    def handle(request):
        if sent is not None:
            sent.append(request)
        time.sleep(wait)
        if error is not None:
            raise error
        return httpx.Response(status, headers=headers, stream=stream)

    return Webhooks(httpx.Client(transport=httpx.MockTransport(handle), trust_env=False), allow_local=False)


def test_a_post_goes_to_the_address_with_the_name_kept_for_the_host_and_the_certificate():
    sent = []
    assert receiver(sent=sent).post(URL, PUBLIC, TOKEN, BODY) == 204
    (request,) = sent
    assert (request.method, str(request.url)) == ("POST", f"https://{PUBLIC}/hooks/jobs?run=1")
    assert (request.headers["host"], request.extensions["sni_hostname"]) == ("shop.example", "shop.example")
    assert (request.headers["authorization"], request.headers["content-type"], request.content) == (
        f"Bearer {TOKEN}",
        "application/json",
        BODY,
    )


def test_a_post_to_an_ipv6_address_and_a_port_of_its_own():
    sent = []
    receiver(sent=sent).post("https://shop.example:8443/x", "2606:2800:220:1::1", TOKEN, BODY)
    assert (str(sent[0].url), sent[0].headers["host"]) == ("https://[2606:2800:220:1::1]:8443/x", "shop.example:8443")


def test_a_post_with_no_address_goes_to_the_url_as_it_is():
    sent = []
    receiver(sent=sent).post("http://doorman:9200/ok", None, TOKEN, BODY)
    assert (str(sent[0].url), sent[0].headers["host"], "sni_hostname" in sent[0].extensions) == (
        "http://doorman:9200/ok",
        "doorman:9200",
        False,
    )


def test_an_attempt_has_3_seconds_to_connect_and_10_in_all():
    sent = []
    receiver(sent=sent).post(URL, PUBLIC, TOKEN, BODY)
    assert sent[0].extensions["timeout"] == {"connect": 3.0, "read": 10.0, "write": 10.0, "pool": 10.0}


def test_a_redirect_is_not_followed():
    sent = []
    assert receiver(302, sent=sent, headers={"location": "https://10.0.0.5/"}).post(URL, PUBLIC, TOKEN, BODY) == 302
    assert len(sent) == 1


def test_the_answer_s_body_is_not_read():
    read = []

    class Endless(httpx.SyncByteStream):
        def __iter__(self):
            read.append(True)
            yield b"x"

    assert receiver(200, stream=Endless()).post(URL, PUBLIC, TOKEN, BODY) == 200
    assert read == []


@pytest.mark.parametrize(
    "error", [httpx.ConnectError("refused"), httpx.ConnectTimeout("slow"), httpx.ReadTimeout("slow"), httpx.RemoteProtocolError("bad")]
)
def test_an_attempt_that_gets_no_answer_is_none(error):
    assert receiver(error=error).post(URL, PUBLIC, TOKEN, BODY) is None


def test_an_attempt_past_its_whole_time_is_none(monkeypatch):
    monkeypatch.setattr(callbacks, "LONGEST_ATTEMPT", 0.05)
    assert receiver(wait=0.2).post(URL, PUBLIC, TOKEN, BODY) is None


def test_a_url_httpx_cannot_read_is_none():
    assert receiver().post("https://shop.example:99999/x", PUBLIC, TOKEN, BODY) is None


def test_a_client_that_takes_settings_from_the_environment_is_refused():
    with pytest.raises(ValueError, match="environment"):
        Webhooks(httpx.Client(), allow_local=False)


def test_the_client_made_for_webhooks_takes_nothing_from_the_environment_and_follows_no_redirect():
    http = callbacks.webhook_client()
    assert (http.trust_env, http.follow_redirects) == (False, False)
    assert Webhooks(http, allow_local=True).allow_local is True


def resolving(monkeypatch, answer):
    """`socket.getaddrinfo` as `answer`, a function of the host and the port; each call kept, with its socket type."""
    asked = []

    def getaddrinfo(host, port, family=0, type=0, *rest):
        asked.append((host, port, type))
        return answer(host, port)

    monkeypatch.setattr(callbacks.socket, "getaddrinfo", getaddrinfo)
    return asked


def an_answer(*addresses):
    return lambda host, port: [
        (socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port)) for address in addresses
    ]


def test_a_name_is_looked_up_once_and_the_post_goes_to_its_first_address(monkeypatch):
    asked, sent = resolving(monkeypatch, an_answer(PUBLIC, "2606:2800:220:1::1", PUBLIC)), []
    assert HttpCallbacks(receiver(sent=sent)).post(URL, TOKEN, BODY) == 204
    assert (asked, str(sent[0].url)) == ([("shop.example", 443, socket.SOCK_STREAM)], f"https://{PUBLIC}/hooks/jobs?run=1")


def test_a_name_with_an_inner_address_among_its_answers_is_not_called(monkeypatch):
    resolving(monkeypatch, an_answer(PUBLIC, "10.0.0.5"))
    sent = []
    assert HttpCallbacks(receiver(sent=sent)).post(URL, TOKEN, BODY) is None
    assert sent == []


@pytest.mark.parametrize("error", [socket.gaierror("no such name"), UnicodeError("label too long"), OSError("no network")])
def test_a_name_that_does_not_resolve_is_not_called(monkeypatch, error):
    def fail(host, port):
        raise error

    resolving(monkeypatch, fail)
    sent = []
    assert HttpCallbacks(receiver(sent=sent)).post(URL, TOKEN, BODY) is None
    assert sent == []


def test_a_name_that_takes_too_long_to_resolve_is_not_called(monkeypatch):
    monkeypatch.setattr(callbacks, "LONGEST_CONNECT", 0.05)
    resolving(monkeypatch, lambda host, port: time.sleep(0.3) or an_answer(PUBLIC)(host, port))
    sent = []
    assert HttpCallbacks(receiver(sent=sent)).post(URL, TOKEN, BODY) is None
    assert sent == []


def test_neither_the_token_nor_the_body_nor_the_query_shows_in_a_log(caplog):
    for webhooks in (receiver(), receiver(500), receiver(error=httpx.ConnectError("refused"))):
        HttpCallbacks(StubWebhooks()).post(URL, TOKEN, BODY)
        webhooks.post(URL, PUBLIC, TOKEN, BODY)
    assert not any(secret in caplog.text for secret in (TOKEN, "ação", "run=1"))


def test_webhooks_given_no_client_make_one_only_when_they_first_post(monkeypatch):
    """The API holds the relay but never posts: it makes no client it would never use or close."""
    made = []

    def webhook_client():
        made.append(1)
        return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(204)), trust_env=False)

    monkeypatch.setattr(callbacks, "webhook_client", webhook_client)
    webhooks = Webhooks(None, allow_local=True)
    assert made == []
    assert [webhooks.post("http://shop:8000/hooks", None, "token", b"{}") for _ in range(2)] == [204, 204]
    assert made == [1]
