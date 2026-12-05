"""Use case: which of these permissions does this person hold on this item? Each answer is the one `check` gives."""

import pytest

from app.modules.access.contract import Check, CheckEach, CheckedEach, Rejected, Unreachable
from tests.fakes.access import FakeDirectory, FakeRelations
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, INVOICE, a_catalog, a_grant, a_person

VIEW_EDIT = CheckEach("billing", ANA, ("invoice:view", "invoice:edit"), INVOICE)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(people=[a_person(roles=("member", "viewer"))], resources=[INVOICE]),
            VIEW_EDIT,
            CheckedEach((("invoice:view", True), ("invoice:edit", False))),
            id="each permission is answered on its own",
        ),
        pytest.param(
            dict(people=[a_person()], resources=[INVOICE], grants=[a_grant()]),
            VIEW_EDIT,
            CheckedEach((("invoice:view", True), ("invoice:edit", True))),
            id="an item role counts",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            CheckEach("billing", ANA, ("invoice:void", "invoice:edit"), INVOICE),
            CheckedEach((("invoice:void", False), ("invoice:edit", True))),
            id="an action no role includes is a no, the others are still asked",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            CheckEach("billing", ANA, ("invoice:view", "invoice:view"), INVOICE),
            CheckedEach((("invoice:view", True),)),
            id="a permission named twice is answered once",
        ),
        pytest.param(
            dict(people=[a_person(roles=())], resources=[INVOICE], grants=[a_grant()]),
            VIEW_EDIT,
            CheckedEach((("invoice:view", False), ("invoice:edit", False))),
            id="a non-member is denied everything even with a leftover grant",
        ),
        pytest.param(
            dict(people=[a_person(enabled=False, roles=("member", "editor"))], resources=[INVOICE]),
            VIEW_EDIT,
            CheckedEach((("invoice:view", False), ("invoice:edit", False))),
            id="a disabled account is denied everything",
        ),
        pytest.param(
            dict(resources=[INVOICE]),
            VIEW_EDIT,
            CheckedEach((("invoice:view", False), ("invoice:edit", False))),
            id="an unknown account is denied everything",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            CheckEach("billing", ANA, ("invoice:view", "report:view"), INVOICE),
            Rejected("The app has no such resource type or action."),
            id="a permission of another type fails the whole request",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            CheckEach("billing", ANA, ("invoice:view", "invoice:fly"), INVOICE),
            Rejected("The app has no such resource type or action."),
            id="an unknown action fails the whole request",
        ),
        pytest.param({}, VIEW_EDIT, Rejected("The resource is not registered."), id="an unknown item is rejected"),
        pytest.param(
            dict(resources=[INVOICE]),
            CheckEach("billing", ANA, (), INVOICE),
            Rejected("A check asks about 1 to 20 different permissions."),
            id="no permission at all is rejected",
        ),
        pytest.param(
            dict(resources=[INVOICE]),
            CheckEach("billing", ANA, tuple(f"invoice:a{n}" for n in range(21)), INVOICE),
            Rejected("A check asks about 1 to 20 different permissions."),
            id="more than twenty permissions are rejected",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            CheckEach("billing", ANA, ("invoice:view",) * 21, INVOICE),
            CheckedEach((("invoice:view", True),)),
            id="duplicates count once toward the twenty",
        ),
        pytest.param(
            dict(people=[a_person()], resources=[INVOICE], relations=FakeRelations(down=True)),
            VIEW_EDIT,
            Unreachable(),
            id="a permission store that is down gives no answer",
        ),
        pytest.param(
            dict(resources=[INVOICE], directory=FakeDirectory(down=True)),
            VIEW_EDIT,
            Unreachable(),
            id="an identity system that is down gives no answer",
        ),
        pytest.param(
            dict(catalogs=[a_catalog(), a_catalog("reports")], people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            CheckEach("reports", ANA, ("invoice:view",), INVOICE),
            Rejected("The resource is not registered."),
            id="another app's item is unknown",
        ),
        pytest.param(
            dict(catalogs=[a_catalog(disabled=True)], people=[a_person(roles=("member", "editor"))], resources=[INVOICE]),
            VIEW_EDIT,
            Rejected("The app is disabled."),
            id="a disabled app gets no answer",
        ),
    ],
)
def test_check_each(given, when, then):
    assert controller(**given).check_each(when) == then


@pytest.mark.parametrize(
    "given",
    [
        pytest.param(dict(people=[a_person(roles=("member", "viewer"))], resources=[INVOICE]), id="an app-wide role"),
        pytest.param(dict(people=[a_person()], resources=[INVOICE], grants=[a_grant()]), id="an item role"),
        pytest.param(dict(people=[a_person(roles=())], resources=[INVOICE], grants=[a_grant()]), id="a non-member"),
        pytest.param(dict(resources=[INVOICE]), id="an unknown account"),
        pytest.param({}, id="an unknown item"),
        pytest.param(dict(catalogs=[a_catalog(disabled=True)], resources=[INVOICE]), id="a disabled app"),
    ],
)
@pytest.mark.parametrize("permission", ["invoice:view", "invoice:edit", "invoice:void", "report:view", "invoice:fly"])
def test_each_answer_is_what_a_single_check_gives(given, permission):
    single = controller(**given).check(Check("billing", ANA, permission, INVOICE))
    each = controller(**given).check_each(CheckEach("billing", ANA, (permission,), INVOICE))
    match each:
        case CheckedEach(((_, allowed),)):
            assert type(single).__name__ == ("Allowed" if allowed else "Denied")
        case _:
            assert each == single


def test_the_permission_store_is_asked_once_with_declared_roles_and_a_cached_person():
    directory, relations = FakeDirectory([a_person(roles=("member", "viewer", "made_by_hand"))]), FakeRelations()
    apps = controller(directory=directory, resources=[INVOICE], relations=relations)
    assert apps.check_each(VIEW_EDIT) == CheckedEach((("invoice:view", True), ("invoice:edit", False)))
    assert (directory.asked_fresh, relations.held, relations.asked) == ([False], {"member", "viewer"}, [("view", "edit")])
