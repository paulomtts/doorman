"""Use case: recognise the app that is calling."""

import pytest

from app.modules.apps.application.ports.token_verifier import Caller
from app.modules.apps.contract import Admitted, Authenticate, Refused, Unreachable
from tests.fakes.apps import FakeTokenVerifier
from tests.modules.apps.application.helpers import an_app, controller
from tests.modules.apps.builders import BILLING, SECOND

VERIFIER = FakeTokenVerifier(
    {
        "service": Caller("service-billing", "billing", issued_at=SECOND),
        "person": Caller("ana", "billing"),
        "stranger": Caller("service-grafana", "grafana"),
    }
)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(apps=[an_app()], verifier=VERIFIER),
            Authenticate("service"),
            Admitted(BILLING, SECOND),
            id="the app's service account is admitted",
        ),
        pytest.param(
            dict(apps=[an_app()], verifier=VERIFIER),
            Authenticate("person"),
            Refused(),
            id="a signed-in person's token for the app is refused",
        ),
        pytest.param(
            dict(apps=[an_app()], verifier=VERIFIER), Authenticate("stranger"), Refused(), id="a client that never registered is refused"
        ),
        pytest.param(
            dict(apps=[an_app(disabled=True)], verifier=VERIFIER), Authenticate("service"), Refused(), id="a disabled app is refused"
        ),
        pytest.param(dict(apps=[an_app()], verifier=VERIFIER), Authenticate("forged"), Refused(), id="an unverifiable token is refused"),
        pytest.param(
            dict(verifier=FakeTokenVerifier(down=True)), Authenticate("service"), Unreachable(), id="unreachable signing keys are reported"
        ),
    ],
)
def test_authenticate(given, when, then):
    assert controller(**given).authenticate(when) == then
