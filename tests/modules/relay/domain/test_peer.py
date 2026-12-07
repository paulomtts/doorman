import pytest

from app.modules.relay.domain.errors import SenderRefused
from app.modules.relay.domain.peer import Peer
from tests.modules.relay.builders import JOBS_URL, SHOP_ACCEPTS, SHOP_ENDPOINTS

CUT_OFF = 1_000


def a_peer(disabled=False, cut_off=None, endpoints=SHOP_ENDPOINTS, publishes=None):
    """`shop`: it takes `print-label` from itself only, and `refund` from itself and `billing`."""
    return Peer("shop", disabled, cut_off, endpoints, SHOP_ACCEPTS, publishes or {})


@pytest.mark.parametrize(
    "job, sender, endpoint",
    [
        pytest.param("print-label", "shop", "jobs", id="its own job with no from_apps is taken from itself"),
        pytest.param("print-label", "billing", None, id="a sender not listed is not taken"),
        pytest.param("refund", "billing", "billing", id="a listed sender is taken at the endpoint"),
        pytest.param("refund", "shop", "billing", id="an app always takes its own job"),
        pytest.param("refund", "crm", None, id="another sender not listed is not taken"),
        pytest.param("archive", "shop", None, id="an undeclared job is not taken, even from itself"),
    ],
)
def test_takes(job, sender, endpoint):
    assert a_peer().takes(job, sender) == endpoint


def test_a_job_whose_endpoint_is_not_declared_is_not_taken():
    assert a_peer(endpoints={}).takes("print-label", "shop") is None


@pytest.mark.parametrize(
    "event, subscriber, heard",
    [
        pytest.param("order-shipped", "crm", True, id="a listed app may hear it"),
        pytest.param("order-shipped", "billing", False, id="an app not listed may not"),
        pytest.param("order-paid", "crm", False, id="an event not published is heard by none"),
    ],
)
def test_lets_hear(event, subscriber, heard):
    assert a_peer(publishes={"order-shipped": ("crm",)}).lets_hear(event, subscriber) is heard


@pytest.mark.parametrize(
    "endpoint, address",
    [
        pytest.param("jobs", (JOBS_URL, None), id="a declared endpoint has its address and no pace"),
        pytest.param("billing", ("https://shop.example/hooks/billing", "hooks"), id="and its pace when it has one"),
        pytest.param("gone", None, id="an endpoint not declared has none"),
    ],
)
def test_address(endpoint, address):
    assert a_peer().address(endpoint) == address


def test_an_enabled_app_on_a_token_from_after_its_cut_off_is_current():
    a_peer(cut_off=CUT_OFF).require_current(CUT_OFF + 1)


@pytest.mark.parametrize(
    "disabled, issued_at",
    [
        pytest.param(True, CUT_OFF + 1, id="a disabled app"),
        pytest.param(False, CUT_OFF, id="a token from the cut-off's own second"),
    ],
)
def test_a_disabled_or_cut_off_sender_is_refused(disabled, issued_at):
    with pytest.raises(SenderRefused):
        a_peer(disabled=disabled, cut_off=CUT_OFF).require_current(issued_at)


@pytest.mark.parametrize(
    "balance, jobs",
    [
        pytest.param("hooks", ("refund",), id="the jobs taken at the endpoints it paces"),
        pytest.param("calls", (), id="a balance that paces no endpoint paces no job"),
    ],
)
def test_paced_jobs(balance, jobs):
    assert a_peer().paced_jobs(balance) == jobs


def test_a_job_whose_endpoint_is_not_declared_is_paced_by_nothing():
    assert (a_peer(endpoints={"jobs": SHOP_ENDPOINTS["jobs"]}).paced_jobs("hooks"), a_peer().paced_by("gone")) == ((), None)
