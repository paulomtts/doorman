"""Use case: an operator cuts an app off, or lets it back."""

import pytest

from app.modules.apps.application.ports.token_verifier import Caller
from app.modules.apps.contract import Admitted, Authenticate, Missing, Refused, SetEnabled, Switched, Unreachable
from tests.fakes.apps import FakeAppRepo, FakeIdentity, FakeTokenVerifier
from tests.fakes.locks import FakeLocks
from tests.modules.apps.application.helpers import an_app, controller
from tests.modules.apps.builders import BILLING, SECOND


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(apps=[an_app()]), SetEnabled(BILLING, False), Switched(False), id="an app is disabled"),
        pytest.param(dict(apps=[an_app(disabled=True)]), SetEnabled(BILLING, True), Switched(True), id="an app is enabled again"),
        pytest.param({}, SetEnabled(BILLING, False), Missing(), id="an unknown app is missing"),
        pytest.param({}, SetEnabled(BILLING, True), Missing(), id="an unknown app cannot be enabled"),
        pytest.param(
            dict(apps=[an_app(disabled=True)]), SetEnabled(BILLING, False), Switched(False), id="an app already disabled is disabled again"
        ),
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
            repo.enable(BILLING, 0)
            return super().hold(key)

    controller(repo=repo, locks=EnabledWhileWaiting()).set_enabled(SetEnabled(BILLING, False))
    assert repo.get(BILLING).disabled is True


def test_a_token_issued_before_an_app_is_enabled_again_stays_refused():
    callers = {
        "held": Caller("service-billing", "billing", issued_at=SECOND),
        "fresh": Caller("service-billing", "billing", issued_at=SECOND + 1),
    }
    apps = controller(apps=[an_app(disabled=True)], verifier=FakeTokenVerifier(callers))
    apps.set_enabled(SetEnabled(BILLING, True))
    assert [apps.authenticate(Authenticate("held")), apps.authenticate(Authenticate("fresh"))] == [Refused(), Admitted(BILLING, SECOND + 1)]


def test_enabling_an_app_already_enabled_leaves_its_tokens_working():
    callers = {"live": Caller("service-billing", "billing", issued_at=SECOND)}
    apps = controller(apps=[an_app()], verifier=FakeTokenVerifier(callers))
    apps.set_enabled(SetEnabled(BILLING, True))
    assert apps.authenticate(Authenticate("live")) == Admitted(BILLING, SECOND)


class NotingTheCutOff(FakeAppRepo):
    """Notes the cut-off in force at the moment the app is marked enabled."""

    def enable(self, id, disables):
        self.cut_off_when_enabled = self.apps[id].cut_off
        return super().enable(id, disables)


def test_an_app_is_marked_enabled_only_once_its_cut_off_is_set():
    repo = NotingTheCutOff([an_app(disabled=True)])
    controller(repo=repo).set_enabled(SetEnabled(BILLING, True))
    assert repo.cut_off_when_enabled == SECOND


def a_failing_disable(repo):
    """An operator's disable, sent from another request, whose own call to the identity system then fails."""
    return lambda: controller(repo=repo, identity=FakeIdentity(down=True)).set_enabled(SetEnabled(BILLING, False))


class DisableDuringTheCall(FakeIdentity):
    def __init__(self, disable):
        super().__init__()
        self.disable, self.answers = disable, []

    def set_enabled(self, client_uuid, enabled):
        super().set_enabled(client_uuid, enabled)
        self.answers += [self.disable()] * enabled


class DisableWhileWaiting(FakeLocks):
    def __init__(self, disable):
        super().__init__()
        self.disable, self.answers = disable, []

    def hold(self, key):
        self.answers.append(self.disable())
        return super().hold(key)


WAS_DISABLED = [pytest.param(False, id="an app already enabled"), pytest.param(True, id="a disabled app")]
FRESH = FakeTokenVerifier({"t": Caller("service-billing", "billing", issued_at=SECOND + 1)})


@pytest.mark.parametrize("disabled", WAS_DISABLED)
def test_a_disable_asked_while_an_enable_holds_the_lock_wins_even_when_the_disable_fails(disabled):
    repo = FakeAppRepo([an_app(disabled=disabled)])
    identity = DisableDuringTheCall(a_failing_disable(repo))
    apps = controller(repo=repo, verifier=FRESH, identity=identity)
    assert apps.set_enabled(SetEnabled(BILLING, True)) == Switched(False)
    assert (identity.answers, apps.authenticate(Authenticate("t")), identity.clients["uuid-billing"]) == ([Unreachable()], Refused(), False)


@pytest.mark.parametrize("disabled", WAS_DISABLED)
def test_a_disable_asked_while_an_enable_waits_for_the_lock_wins_even_when_the_disable_fails(disabled):
    repo, identity = FakeAppRepo([an_app(disabled=disabled)]), FakeIdentity()
    locks = DisableWhileWaiting(a_failing_disable(repo))
    apps = controller(repo=repo, verifier=FRESH, identity=identity, locks=locks)
    assert apps.set_enabled(SetEnabled(BILLING, True)) == Switched(False)
    assert (locks.answers, apps.authenticate(Authenticate("t")), identity.clients) == ([Unreachable()], Refused(), {})


def test_an_enable_asked_after_a_disable_wins():
    repo = FakeAppRepo([an_app()])
    verifier = FakeTokenVerifier({"t": Caller("service-billing", "billing", issued_at=SECOND + 1)})
    apps = controller(repo=repo, verifier=verifier)
    answers = [apps.set_enabled(SetEnabled(BILLING, False)), apps.set_enabled(SetEnabled(BILLING, True))]
    assert (answers, apps.authenticate(Authenticate("t"))) == ([Switched(False), Switched(True)], Admitted(BILLING, SECOND + 1))


class UnrecordedEnable(FakeAppRepo):
    def enable(self, id, disables):
        raise RuntimeError("the database is down")


def test_an_enable_that_cannot_be_recorded_leaves_the_app_refused_by_doorman():
    repo, identity = UnrecordedEnable([an_app(disabled=True)]), FakeIdentity()
    with pytest.raises(RuntimeError):
        controller(repo=repo, identity=identity).set_enabled(SetEnabled(BILLING, True))
    assert (repo.get(BILLING).disabled, repo.get(BILLING).cut_off, identity.clients) == (True, SECOND, {"uuid-billing": True})
