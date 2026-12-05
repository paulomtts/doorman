from contextlib import nullcontext
from functools import partial

import pytest

from app.modules.relay.domain.delivery import EVENT, FAILED, JOB, LONGEST_WAIT, MOST_PAYLOAD, PENDING, DeliveryRules, Waiting
from app.modules.relay.domain.errors import PayloadTooLarge, SendInvalid
from app.modules.relay.domain.peer import Peer
from app.modules.relay.domain.values import DeliveryId

PASSES = nullcontext()


def refused():
    return pytest.raises(SendInvalid)


def a_string_of(length, letter="a"):
    """A JSON string whose text is `length` letters."""
    return f'"{letter * length}"'


@pytest.mark.parametrize(
    "attempts, after",
    [
        pytest.param(1, (PENDING, 1010), id="the first failure waits 10 seconds"),
        pytest.param(2, (PENDING, 1060), id="the second a minute"),
        pytest.param(3, (PENDING, 1300), id="the third 5 minutes"),
        pytest.param(4, (PENDING, 2800), id="the fourth 30 minutes"),
        pytest.param(5, (PENDING, 8200), id="the fifth 2 hours"),
        pytest.param(6, (FAILED, None), id="the sixth is the last"),
    ],
)
def test_after_failure(attempts, after):
    assert DeliveryRules.after_failure(attempts, 1000) == after


def test_a_job_with_no_max_wait_may_wait_7_days():
    assert DeliveryRules.check_send("refund", "{}", None, None) == LONGEST_WAIT == 604_800


def test_a_max_wait_is_the_seconds_it_may_wait():
    assert DeliveryRules.check_send("refund", "{}", 3600, "k") == 3600


@pytest.mark.parametrize(
    "call, raises",
    [
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", 1, None), PASSES, id="a max_wait of 1 passes"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", 604_800, None), PASSES, id="a max_wait of 7 days passes"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", 0, None), refused(), id="a max_wait of 0 is refused"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", 604_801, None), refused(), id="over 7 days is refused"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", True, None), refused(), id="a bool is not a max_wait"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", 1.5, None), refused(), id="a fraction is not a max_wait"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", None, "k" * 100), PASSES, id="a key of 100 passes"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", None, "k" * 101), refused(), id="a key of 101 is refused"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", None, ""), refused(), id="an empty key is refused"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", None, "a\x00b"), refused(), id="a null in a key"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{}", None, "a\ud800"), refused(), id="a lone surrogate in a key"),
        pytest.param(partial(DeliveryRules.check_send, "r", "{}", None, None), PASSES, id="a name of one letter passes"),
        pytest.param(partial(DeliveryRules.check_send, "a" * 40, "{}", None, None), PASSES, id="a name of 40 passes"),
        pytest.param(partial(DeliveryRules.check_send, "a" * 41, "{}", None, None), refused(), id="a name of 41 is refused"),
        pytest.param(partial(DeliveryRules.check_send, "Refund", "{}", None, None), refused(), id="a capital is off the pattern"),
        pytest.param(partial(DeliveryRules.check_send, "1refund", "{}", None, None), refused(), id="a leading digit is off it"),
        pytest.param(partial(DeliveryRules.check_send, "re.fund", "{}", None, None), refused(), id="a dot is off it"),
        pytest.param(partial(DeliveryRules.check_send, "", "{}", None, None), refused(), id="an empty name is off it"),
        pytest.param(partial(DeliveryRules.check_send, "refund\n", "{}", None, None), refused(), id="a trailing line break"),
        pytest.param(partial(DeliveryRules.check_send, 7, "{}", None, None), refused(), id="a number is not a name"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "null", None, None), PASSES, id="null is a payload"),
        pytest.param(partial(DeliveryRules.check_send, "refund", '"ação ✓"', None, None), PASSES, id="text with accents"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "{", None, None), refused(), id="a payload that is not JSON"),
        pytest.param(partial(DeliveryRules.check_send, "refund", "NaN", None, None), refused(), id="NaN is not JSON"),
        pytest.param(partial(DeliveryRules.check_send, "refund", '"\ud800"', None, None), refused(), id="a lone surrogate"),
        pytest.param(partial(DeliveryRules.check_send, "refund", b"{}", None, None), refused(), id="bytes are not JSON text"),
        pytest.param(
            partial(DeliveryRules.check_send, "refund", a_string_of(MOST_PAYLOAD - 2), None, None), PASSES, id="65,536 bytes pass"
        ),
        pytest.param(
            partial(DeliveryRules.check_send, "refund", a_string_of(MOST_PAYLOAD - 1), None, None),
            pytest.raises(PayloadTooLarge),
            id="65,537 bytes are too large",
        ),
        pytest.param(
            partial(DeliveryRules.check_send, "refund", a_string_of(30_000, "é"), None, None),
            PASSES,
            id="30,000 é are their 60,002 UTF-8 bytes and pass",
        ),
        pytest.param(
            partial(DeliveryRules.check_send, "refund", a_string_of(33_000, "é"), None, None),
            pytest.raises(PayloadTooLarge),
            id="33,000 é are 66,002 bytes, too large though fewer characters",
        ),
    ],
)
def test_check_send(call, raises):
    with raises:
        call()


def test_a_refusal_never_shows_the_payload():
    with pytest.raises(SendInvalid) as refusal:
        DeliveryRules.check_send("refund", '{"secret": "hunter2"', None, None)
    assert "hunter2" not in str(refusal.value)


def test_a_waiting_job_s_repr_never_shows_its_payload():
    job = Waiting("id", "job", "billing", "shop", "refund", '{"secret": "hunter2"}', 0)
    assert "hunter2" not in repr(job)


def a_peer(name, disabled=False, accepts=None):
    return Peer(name, disabled, None, {"jobs": ("https://shop.example/hooks", None)}, accepts or {}, {})


SHOP = a_peer("shop", accepts={"refund": ("jobs", ("billing",))})


@pytest.mark.parametrize(
    "kind, sender, receiver, endpoint",
    [
        pytest.param(JOB, a_peer("billing"), SHOP, "jobs", id="a job the receiver takes from the sender goes to its endpoint"),
        pytest.param(JOB, a_peer("billing", disabled=True), SHOP, None, id="not from a disabled sender"),
        pytest.param(JOB, None, SHOP, None, id="not from a sender that is gone"),
        pytest.param(JOB, a_peer("billing"), None, None, id="not to a receiver that is gone"),
        pytest.param(JOB, a_peer("crm"), SHOP, None, id="not from a sender the receiver does not take it from"),
        pytest.param(EVENT, a_peer("billing"), SHOP, None, id="not an event, not yet"),
    ],
)
def test_endpoint(kind, sender, receiver, endpoint):
    assert DeliveryRules.endpoint(kind, "refund", sender, receiver) == endpoint


def test_the_body_carries_the_payload_as_it_was_sent():
    job = Waiting(DeliveryId("d1"), JOB, "billing", "shop", "refund", '{"text": "ação ✓", "n": 1.0e10}', 0)
    assert DeliveryRules.body(job, 2) == (
        '{"id":"d1","kind":"job","sender":"billing","name":"refund","payload":{"text": "ação ✓", "n": 1.0e10},"attempt":2}'
    )
