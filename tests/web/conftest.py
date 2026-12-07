from collections.abc import Callable
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient

from app.modules.apps.contract import Admitted, Allowed, AppId, Passed
from app.web.responses import invalid_request
from app.web.routes import credits as credit_routes
from app.web.routes import health, logs, members, operator, registration, resources
from app.web.routes import relay as relay_routes


@pytest.fixture
def client() -> Callable[..., TestClient]:
    """The entry point around fake controllers: every caller is admitted as `billing` unless a test says otherwise."""

    def build(access: object = None, intake: object = None, credits: object = None, relay: object = None, **answers: object) -> TestClient:
        web = FastAPI()
        web.add_exception_handler(RequestValidationError, invalid_request)
        defaults = {"authenticate": Admitted(AppId("billing")), "authenticate_operator": Allowed(), "throttle": Passed()}
        web.state.apps = Mock(**{f"{name}.return_value": value for name, value in (defaults | answers).items()})
        web.state.access = access or Mock()
        web.state.logs = intake or Mock()
        web.state.credits = credits or Mock()
        web.state.relay = relay or Mock()
        for routes in (health, operator, registration, members, resources, logs, credit_routes, relay_routes):
            web.include_router(routes.router)
        return TestClient(web, headers={"Authorization": "Bearer token"})

    return build
