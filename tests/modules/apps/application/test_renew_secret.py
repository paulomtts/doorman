"""Use case: an operator replaces an app's secret."""

from datetime import timedelta

import pytest

from app.modules.apps.application.ports.token_verifier import Caller
from app.modules.apps.contract import Admitted, Authenticate, Missing, Refused, Renewed, RenewSecret, Unreachable
from tests.fakes.apps import FakeAppRepo, FakeIdentity, FakeTokenVerifier
from tests.fakes.locks import FakeLocks
from tests.modules.apps.application.helpers import an_app, controller
from tests.modules.apps.builders import BILLING, NOW, SECOND


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(apps=[an_app()]), RenewSecret(BILLING), Renewed("new-secret"), id="a new secret is returned"),
        pytest.param({}, RenewSecret(BILLING), Missing(), id="an unknown app is missing"),
        pytest.param(
            dict(apps=[an_app(disabled=True)]), RenewSecret(BILLING), Renewed("new-secret"), id="a disabled app's secret is renewed"
        ),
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


SERVICE = dict(
    before=Caller("service-billing", "billing", issued_at=SECOND - 1),
    same=Caller("service-billing", "billing", issued_at=SECOND),
    after=Caller("service-billing", "billing", issued_at=SECOND + 1),
)


def test_a_token_issued_up_to_the_renewal_is_refused():
    apps = controller(apps=[an_app()], verifier=FakeTokenVerifier(SERVICE))
    apps.renew_secret(RenewSecret(BILLING))
    answers = [apps.authenticate(Authenticate(token)) for token in ("before", "same", "after")]
    assert answers == [Refused(), Refused(), Admitted(BILLING, SECOND + 1)]


def test_old_tokens_are_cut_off_before_the_renewal_waits_for_the_lock():
    apps = controller(apps=[an_app()], verifier=FakeTokenVerifier(SERVICE), locks=FakeLocks(busy=True))
    assert apps.renew_secret(RenewSecret(BILLING)) == Unreachable()
    assert apps.authenticate(Authenticate("same")) == Refused()


class Ticking:
    """A clock that has moved on by the time it is asked again."""

    def __init__(self, *moments):
        self._moments = list(moments)

    def now(self):
        return self._moments.pop(0) if len(self._moments) > 1 else self._moments[0]


@pytest.mark.parametrize(
    "identity",
    [
        pytest.param(FakeIdentity(), id="the renewal succeeds"),
        pytest.param(FakeIdentity(down=True), id="the identity system fails, perhaps after renewing"),
    ],
)
def test_tokens_issued_while_the_renewal_waited_are_cut_off_too(identity):
    callers = {"meanwhile": Caller("service-billing", "billing", issued_at=SECOND + 3)}
    clock = Ticking(NOW, NOW + timedelta(seconds=5))
    apps = controller(apps=[an_app()], identity=identity, verifier=FakeTokenVerifier(callers), clock=clock)
    apps.renew_secret(RenewSecret(BILLING))
    assert apps.authenticate(Authenticate("meanwhile")) == Refused()


def test_a_later_cut_off_is_not_moved_back_by_an_earlier_one():
    clock, callers = Ticking(NOW + timedelta(seconds=5), NOW), {"t": Caller("service-billing", "billing", issued_at=SECOND + 3)}
    apps = controller(apps=[an_app()], verifier=FakeTokenVerifier(callers), clock=clock)
    apps.renew_secret(RenewSecret(BILLING))
    assert apps.authenticate(Authenticate("t")) == Refused()


def test_a_disabled_app_stays_disabled_after_its_secret_is_renewed():
    repo = FakeAppRepo([an_app(disabled=True)])
    controller(repo=repo).renew_secret(RenewSecret(BILLING))
    assert (repo.get(BILLING).disabled, repo.get(BILLING).cut_off) == (True, SECOND)


class SecondCutOffFails(FakeAppRepo):
    def set_cut_off(self, id, at):
        if self.apps[id].cut_off is not None:
            raise RuntimeError("the database is down")
        super().set_cut_off(id, at)


def test_a_renewal_whose_second_cut_off_fails_keeps_the_first():
    repo, identity = SecondCutOffFails([an_app()]), FakeIdentity()
    with pytest.raises(RuntimeError):
        controller(repo=repo, identity=identity).renew_secret(RenewSecret(BILLING))
    assert repo.get(BILLING).cut_off == SECOND
