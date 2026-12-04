"""Use case: recognise an operator."""

import pytest

from app.modules.apps.application.ports.token_verifier import Caller
from app.modules.apps.contract import Allowed, AuthenticateOperator, Refused, Unreachable
from tests.fakes.apps import FakeTokenVerifier
from tests.modules.apps.application.helpers import controller

ADMIN = frozenset({"doorman-admin"})
VERIFIER = FakeTokenVerifier(
    {
        "operator": Caller("ana", "doorman-operator", ADMIN),
        "no-role": Caller("bo", "doorman-operator"),
        "through-an-app": Caller("ana", "billing", ADMIN),
    }
)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(verifier=VERIFIER), AuthenticateOperator("operator"), Allowed(), id="an operator is allowed"),
        pytest.param(dict(verifier=VERIFIER), AuthenticateOperator("no-role"), Refused(), id="a person without the role is refused"),
        pytest.param(
            dict(verifier=VERIFIER), AuthenticateOperator("through-an-app"), Refused(), id="an operator signed in to an app is refused"
        ),
        pytest.param(dict(verifier=VERIFIER), AuthenticateOperator("forged"), Refused(), id="an unverifiable token is refused"),
        pytest.param(
            dict(verifier=FakeTokenVerifier(down=True)),
            AuthenticateOperator("operator"),
            Unreachable(),
            id="unreachable signing keys are reported",
        ),
    ],
)
def test_authenticate_operator(given, when, then):
    assert controller(**given).authenticate_operator(when) == then
