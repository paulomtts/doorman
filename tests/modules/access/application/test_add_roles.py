"""Use case: an app gives a member more roles."""

import pytest

from app.modules.access.contract import AddRoles, Done, Rejected, Unreachable
from tests.fakes.access import FakeDirectory
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, a_person


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(people=[a_person()]), AddRoles("billing", ANA, ("editor",)), Done(), id="a member gets a role"),
        pytest.param(
            dict(people=[a_person(roles=())]),
            AddRoles("billing", ANA, ("editor",)),
            Rejected("The person is not a member of the app."),
            id="a non-member is rejected",
        ),
        pytest.param(
            {},
            AddRoles("billing", ANA, ("editor",)),
            Rejected("The person is not a member of the app."),
            id="an unknown account looks like a non-member",
        ),
        pytest.param(
            dict(people=[a_person()]),
            AddRoles("billing", ANA, ("owner",)),
            Rejected("The app has no role: owner."),
            id="an undeclared role is rejected",
        ),
        pytest.param(
            dict(directory=FakeDirectory(down=True)),
            AddRoles("billing", ANA, ("editor",)),
            Unreachable(),
            id="an identity system that is down is reported",
        ),
    ],
)
def test_add_roles(given, when, then):
    assert controller(**given).add_roles(when) == then


def test_adding_a_role_looks_at_the_person_afresh():
    directory = FakeDirectory([a_person()])
    controller(directory=directory).add_roles(AddRoles("billing", ANA, ("editor",)))
    assert directory.asked_fresh == [True]
