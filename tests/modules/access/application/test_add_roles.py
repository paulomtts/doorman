"""Use case: an app gives a member more roles."""

import pytest

from app.modules.access.contract import AddRoles, Done, Rejected, Unreachable
from tests.fakes.access import FakeDirectory
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, a_catalog, a_person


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
            dict(people=[a_person(roles=("editor",))]),
            AddRoles("billing", ANA, ("member",)),
            Rejected("The person is not a member of the app."),
            id="member cannot be added: only an invitation makes a member",
        ),
        pytest.param(
            dict(people=[a_person()]), AddRoles("billing", ANA, ("member",)), Done(), id="member added to a member changes nothing"
        ),
        pytest.param(
            dict(directory=FakeDirectory(down=True)),
            AddRoles("billing", ANA, ("editor",)),
            Unreachable(),
            id="an identity system that is down is reported",
        ),
        pytest.param(
            dict(people=[a_person()], catalogs=[a_catalog(disabled=True)]),
            AddRoles("billing", ANA, ()),
            Rejected("The app is disabled."),
            id="an empty list for a disabled app",
        ),
        pytest.param(
            dict(people=[a_person()], catalogs=[a_catalog(cut_off=1_000)]),
            AddRoles("billing", ANA, (), issued_at=1_000),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="an empty list with a token from before the cut-off",
        ),
    ],
)
def test_add_roles(given, when, then):
    assert controller(**given).add_roles(when) == then


def test_adding_a_role_looks_at_the_person_afresh():
    directory = FakeDirectory([a_person()])
    controller(directory=directory).add_roles(AddRoles("billing", ANA, ("editor",)))
    assert directory.asked_fresh == [True]
