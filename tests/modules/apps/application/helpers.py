from app.modules.apps.application.controller import AppsController
from app.modules.apps.application.services.gate_service import GateService
from app.modules.apps.application.services.operations_service import OperationsService
from app.modules.apps.application.services.registration_service import RegistrationService
from app.modules.apps.domain.app import App
from app.modules.apps.domain.published import Branding
from app.modules.apps.domain.values import AppId
from tests.fakes.apps import (
    FakeAppRepo,
    FakeIdentity,
    FakePermissionModel,
    FakeRateLimiter,
    FakeTokenRepo,
    FakeTokenVerifier,
    FakeUsage,
)
from tests.fakes.clock import FakeClock
from tests.fakes.locks import FakeLocks
from tests.modules.apps.builders import BILLING, LATER, NOW, a_definition, digest


def an_app(definition=None, disabled=False, cut_off=None):
    return App(BILLING, definition or a_definition(), "uuid-billing", "service-billing", "store", "model-1", disabled, cut_off)


def another_app(title=None):
    """`reports`, branded with `title` when one is given."""
    definition = a_definition(name="reports", branding=Branding(title=title) if title else None)
    return App(AppId("reports"), definition, "uuid-reports", "service-reports", "store-2", "model-2")


def controller(
    apps=(),
    tokens=("good",),
    identity=None,
    models=None,
    usage=None,
    verifier=None,
    hits=0,
    repo=None,
    locks=None,
    limiter=None,
    clock=None,
    token_repo=None,
    allow_local_callbacks=False,
):
    repo, locks = repo or FakeAppRepo(apps), locks or FakeLocks()
    identity = identity or FakeIdentity()
    token_repo = token_repo or FakeTokenRepo({digest(token): ("billing", LATER) for token in tokens})
    models, usage = models or FakePermissionModel(), usage or FakeUsage()
    registration = RegistrationService(repo, token_repo, identity, models, usage, FakeClock(NOW), False, allow_local_callbacks, locks)
    clock = clock or FakeClock(NOW)
    gate = GateService(repo, verifier or FakeTokenVerifier(), limiter or FakeRateLimiter(hits), clock, "doorman-operator")
    return AppsController(registration, OperationsService(repo, identity, locks, clock), gate)
