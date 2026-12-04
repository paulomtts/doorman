"""Use case: an operator replaces an app's secret."""

import pytest

from app.modules.apps.contract import Missing, Renewed, RenewSecret, Unreachable
from tests.fakes.apps import FakeIdentity
from tests.fakes.locks import FakeLocks
from tests.modules.apps.application.helpers import an_app, controller
from tests.modules.apps.builders import BILLING


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(apps=[an_app()]), RenewSecret(BILLING), Renewed("new-secret"), id="a new secret is returned"),
        pytest.param({}, RenewSecret(BILLING), Missing(), id="an unknown app is missing"),
        pytest.param(
            dict(apps=[an_app()], identity=FakeIdentity(down=True)),
            RenewSecret(BILLING),
            Unreachable(),
            id="an identity system that is down is reported",
        ),
    ],
)
def test_renew_secret(given, when, then):
    assert controller(**given).renew_secret(when) == then


def test_a_secret_is_replaced_under_the_apps_lock():
    locks = FakeLocks()
    controller(apps=[an_app()], locks=locks).renew_secret(RenewSecret(BILLING))
    assert locks.taken == ["billing"]
