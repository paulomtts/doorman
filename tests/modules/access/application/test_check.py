"""Use case: may this person do this to this item?"""

import pytest

from app.modules.access.contract import Allowed, Check, Denied, Rejected, Unreachable
from tests.fakes.access import FakeDirectory, FakeRelations
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, INVOICE, a_catalog, a_grant, a_person

EDIT = Check("billing", ANA, "invoice:edit", INVOICE)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            EDIT,
            Allowed(),
            id="an app-wide role counts on every item",
        ),
        pytest.param(dict(people=[a_person()], resources=[INVOICE], grants=[a_grant()]), EDIT, Allowed(), id="an item role counts"),
        pytest.param(
            dict(people=[a_person(roles=("member", "viewer"))], resources=[INVOICE]),
            EDIT,
            Denied(),
            id="a role without the permission is denied",
        ),
        pytest.param(
            dict(people=[a_person(roles=())], resources=[INVOICE], grants=[a_grant()]),
            EDIT,
            Denied(),
            id="a non-member is denied even with a leftover grant",
        ),
        pytest.param(
            dict(people=[a_person(enabled=False, roles=("member", "editor"))], resources=[INVOICE]),
            EDIT,
            Denied(),
            id="a disabled account is denied",
        ),
        pytest.param(dict(resources=[INVOICE]), EDIT, Denied(), id="an unknown account is denied"),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            Check("billing", ANA, "invoice:void", INVOICE),
            Denied(),
            id="an action no role includes is denied",
        ),
        pytest.param(
            dict(resources=[INVOICE]),
            Check("billing", ANA, "report:view", INVOICE),
            Rejected("The app has no such resource type or action."),
            id="a permission of another type is rejected",
        ),
        pytest.param({}, EDIT, Rejected("The resource is not registered."), id="an unknown item is rejected"),
        pytest.param(
            dict(people=[a_person()], resources=[INVOICE], relations=FakeRelations(down=True)),
            EDIT,
            Unreachable(),
            id="a permission store that is down gives no answer",
        ),
        pytest.param(
            dict(resources=[INVOICE], directory=FakeDirectory(down=True)),
            EDIT,
            Unreachable(),
            id="an identity system that is down gives no answer",
        ),
        pytest.param(
            dict(catalogs=[a_catalog(), a_catalog("reports")], people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            Check("reports", ANA, "invoice:edit", INVOICE),
            Rejected("The resource is not registered."),
            id="another app's item is unknown",
        ),
        pytest.param(
            dict(catalogs=[a_catalog(disabled=True)], people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            EDIT,
            Rejected("The app is disabled."),
            id="a disabled app gets no answer",
        ),
        pytest.param(
            dict(people=[a_person(activated=False, roles=("member", "editor"))], resources=[INVOICE]),
            EDIT,
            Allowed(),
            id="a member who never set a password counts as any member",
        ),
    ],
)
def test_check(given, when, then):
    assert controller(**given).check(when) == then


def test_a_check_may_use_a_cached_person_and_asks_only_about_declared_roles():
    directory, relations = FakeDirectory([a_person(roles=("member", "editor", "made_by_hand"))]), FakeRelations()
    apps = controller(directory=directory, resources=[INVOICE], relations=relations)
    assert apps.check(EDIT) == Allowed()
    assert (directory.asked_fresh, relations.held) == ([False], {"member", "editor"})
