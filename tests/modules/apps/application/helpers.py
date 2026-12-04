from app.modules.apps.application.controller import AppsController
from app.modules.apps.application.services.gate_service import GateService
from app.modules.apps.application.services.operations_service import OperationsService
from app.modules.apps.application.services.registration_service import RegistrationService
from app.modules.apps.domain.app import App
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


def an_app(definition=None, disabled=False):
    return App(BILLING, definition or a_definition(), "uuid-billing", "service-billing", "store", "model-1", disabled)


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
):
    repo, locks = repo or FakeAppRepo(apps), locks or FakeLocks()
    identity = identity or FakeIdentity()
    token_repo = FakeTokenRepo({digest(token): LATER for token in tokens})
    models, usage = models or FakePermissionModel(), usage or FakeUsage()
    registration = RegistrationService(repo, token_repo, identity, models, usage, FakeClock(NOW), False, locks)
    gate = GateService(repo, verifier or FakeTokenVerifier(), limiter or FakeRateLimiter(hits), clock or FakeClock(NOW), "doorman-operator")
    return AppsController(registration, OperationsService(repo, identity, locks), gate)
