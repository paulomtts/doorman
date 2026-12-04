"""Use case: an operator cuts an app off, or lets it back."""

import pytest

from app.modules.apps.application.ports.token_verifier import Caller
from app.modules.apps.contract import Authenticate, Missing, Refused, SetEnabled, Switched, Unreachable
from tests.fakes.apps import FakeAppRepo, FakeIdentity, FakeTokenVerifier
from tests.fakes.locks import FakeLocks
from tests.modules.apps.application.helpers import an_app, controller
from tests.modules.apps.builders import BILLING


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(apps=[an_app()]), SetEnabled(BILLING, False), Switched(False), id="an app is disabled"),
        pytest.param(dict(apps=[an_app(disabled=True)]), SetEnabled(BILLING, True), Switched(True), id="an app is enabled again"),
        pytest.param({}, SetEnabled(BILLING, False), Missing(), id="an unknown app is missing"),
        pytest.param(
            dict(apps=[an_app()], identity=FakeIdentity(down=True)),
            SetEnabled(BILLING, False),
            Unreachable(),
            id="an identity system that is down is reported",
        ),
    ],
)
def test_set_enabled(given, when, then):
    assert controller(**given).set_enabled(when) == then


def test_a_disabled_app_is_refused_even_when_the_identity_system_failed():
    verifier = FakeTokenVerifier({"t": Caller("service-billing", "billing")})
    apps = controller(apps=[an_app()], identity=FakeIdentity(down=True), verifier=verifier)
    assert apps.set_enabled(SetEnabled(BILLING, False)) == Unreachable()
    assert apps.authenticate(Authenticate("t")) == Refused()


@pytest.mark.parametrize(
    "disabled, enabled",
    [pytest.param(False, False, id="disabling is kept"), pytest.param(True, True, id="enabling is kept")],
)
def test_the_switch_is_stored_under_the_apps_lock(disabled, enabled):
    repo, locks = FakeAppRepo([an_app(disabled=disabled)]), FakeLocks()
    controller(repo=repo, locks=locks).set_enabled(SetEnabled(BILLING, enabled))
    assert (repo.get(BILLING).disabled, locks.taken) == (not enabled, ["billing"])


def test_an_enable_the_identity_system_never_heard_of_is_not_kept():
    repo = FakeAppRepo([an_app(disabled=True)])
    controller(repo=repo, identity=FakeIdentity(down=True)).set_enabled(SetEnabled(BILLING, True))
    assert repo.get(BILLING).disabled is True


def test_a_disable_takes_effect_at_once_even_when_the_apps_lock_is_busy():
    repo = FakeAppRepo([an_app()])
    assert controller(repo=repo, locks=FakeLocks(busy=True)).set_enabled(SetEnabled(BILLING, False)) == Unreachable()
    assert repo.get(BILLING).disabled is True


def test_an_enable_waits_for_the_lock_before_taking_effect():
    repo = FakeAppRepo([an_app(disabled=True)])
    controller(repo=repo, locks=FakeLocks(busy=True)).set_enabled(SetEnabled(BILLING, True))
    assert repo.get(BILLING).disabled is True


def test_an_enable_that_finishes_while_a_disable_waits_does_not_win():
    repo = FakeAppRepo([an_app()])

    class EnabledWhileWaiting(FakeLocks):
        def hold(self, key):
            repo.set_disabled(BILLING, False)
            return super().hold(key)

    controller(repo=repo, locks=EnabledWhileWaiting()).set_enabled(SetEnabled(BILLING, False))
    assert repo.get(BILLING).disabled is True
