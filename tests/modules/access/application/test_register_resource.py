"""Use case: an app registers an item it protects."""

import pytest

from app.modules.access.contract import Done, RegisterResource, Rejected, Resource, Unreachable
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import INVOICE


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param({}, RegisterResource("billing", INVOICE), Done(), id="a declared type is registered"),
        pytest.param(dict(resources=[INVOICE]), RegisterResource("billing", INVOICE), Done(), id="registering twice is harmless"),
        pytest.param(
            {},
            RegisterResource("billing", Resource("contract", "1")),
            Rejected("The app has no such resource type or action."),
            id="an undeclared type is rejected",
        ),
        pytest.param(
            {},
            RegisterResource("billing", Resource("invoice", "1#member")),
            Rejected("A resource ID is 1 to 128 letters, digits or _ - . @ | =."),
            id="an ID that could name a relation is rejected",
        ),
        pytest.param(
            dict(locks=FakeLocks(busy=True)),
            RegisterResource("billing", INVOICE),
            Unreachable(),
            id="a lock that cannot be had is reported",
        ),
    ],
)
def test_register_resource(given, when, then):
    assert controller(**given).register_resource(when) == then
