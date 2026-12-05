import pytest

from app.modules.apps.domain.app import App
from app.modules.apps.domain.errors import CallerRefused
from tests.modules.apps.builders import BILLING, a_definition

CUT_OFF = 1_000


def an_app(disabled=False, cut_off=CUT_OFF):
    return App(BILLING, a_definition(), "uuid", "service-billing", "store", "model", disabled, cut_off)


@pytest.mark.parametrize(
    "subject, disabled, issued_at",
    [
        pytest.param("ana", False, CUT_OFF + 1, id="someone other than the service account"),
        pytest.param("service-billing", True, CUT_OFF + 1, id="a disabled app"),
        pytest.param("service-billing", False, CUT_OFF, id="a token issued in the second of the cut-off"),
        pytest.param("service-billing", False, CUT_OFF - 1, id="a token issued before the cut-off"),
    ],
)
def test_an_app_does_not_admit(subject, disabled, issued_at):
    with pytest.raises(CallerRefused):
        an_app(disabled).admit(subject, issued_at)


@pytest.mark.parametrize(
    "cut_off, issued_at",
    [
        pytest.param(CUT_OFF, CUT_OFF + 1, id="a token issued after the cut-off"),
        pytest.param(None, 0, id="an app never cut off"),
    ],
)
def test_an_app_admits_its_service_account(cut_off, issued_at):
    an_app(cut_off=cut_off).admit("service-billing", issued_at)
