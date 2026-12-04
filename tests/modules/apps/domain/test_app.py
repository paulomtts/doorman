import pytest

from app.modules.apps.domain.app import App
from app.modules.apps.domain.errors import CallerRefused
from tests.modules.apps.builders import BILLING, a_definition


@pytest.mark.parametrize(
    "subject, disabled",
    [
        pytest.param("ana", False, id="someone other than the service account"),
        pytest.param("service-billing", True, id="a disabled app"),
    ],
)
def test_an_app_does_not_admit(subject, disabled):
    app = App(BILLING, a_definition(), "uuid", "service-billing", "store", "model", disabled)
    with pytest.raises(CallerRefused):
        app.admit(subject)
