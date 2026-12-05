"""Use case: which of the app's items of one type may this person act on, with this permission?"""

import pytest

from app.modules.access.contract import (
    AddRoles,
    Allowed,
    AllowedListed,
    Check,
    DeleteResource,
    Done,
    GrantRole,
    ListAllowed,
    RegisterResource,
    Rejected,
    RemoveRoles,
    Resource,
    RevokeRole,
    Unreachable,
)
from tests.fakes.access import FakeDirectory, FakeRecords, FakeRelations
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, a_catalog, a_grant, a_person

BO = "00000000-0000-0000-0000-00000000000b"
ONE, TWO, THREE = Resource("invoice", "1"), Resource("invoice", "2"), Resource("invoice", "3")
ITEMS = [ONE, TWO, THREE]
EDITABLE = ListAllowed("billing", ANA, "invoice:edit", "invoice")
NOT_A_TYPE = "The app has no such resource type or action."


def records_of(app, resources=(), grants=()):
    """Items and grants that belong to `app` alone."""
    records = FakeRecords()
    for resource in resources:
        records.add_resource(app, resource)
    for grant in grants:
        records.add_grant(app, grant)
    return records


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=ITEMS),
            EDITABLE,
            AllowedListed(("1", "2", "3")),
            id="an app-wide role lists every registered item of the type",
        ),
        pytest.param(
            dict(people=[a_person()], resources=ITEMS, grants=[a_grant(resource=TWO)]),
            EDITABLE,
            AllowedListed(("2",)),
            id="an item role lists that item only",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "viewer"))], resources=ITEMS, grants=[a_grant(resource=ONE, role="viewer")]),
            EDITABLE,
            AllowedListed(()),
            id="roles without the permission list nothing",
        ),
        pytest.param(
            dict(people=[a_person(roles=("editor",))], resources=ITEMS, grants=[a_grant(resource=ONE)]),
            EDITABLE,
            AllowedListed(()),
            id="a non-member lists nothing even with a leftover role and grant",
        ),
        pytest.param(
            dict(people=[a_person(enabled=False, roles=("member", "editor"))], resources=ITEMS),
            EDITABLE,
            AllowedListed(()),
            id="a disabled account lists nothing",
        ),
        pytest.param(dict(resources=ITEMS), EDITABLE, AllowedListed(()), id="an unknown account lists nothing, as a non-member"),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=ITEMS),
            ListAllowed("billing", ANA, "invoice:void", "invoice"),
            AllowedListed(()),
            id="an action no role includes lists nothing",
        ),
        pytest.param(
            dict(people=[a_person(activated=False, roles=("member", "editor"))], resources=ITEMS),
            EDITABLE,
            AllowedListed(("1", "2", "3")),
            id="a member who never set a password counts as any member",
        ),
        pytest.param(
            dict(people=[a_person()], resources=ITEMS, grants=[a_grant(resource=TWO)], relations=FakeRelations()),
            EDITABLE,
            AllowedListed(()),
            id="a grant on record that the permission store does not hold is not listed",
        ),
        pytest.param(
            dict(people=[a_person()], resources=[ONE], grants=[a_grant(resource=TWO)]),
            EDITABLE,
            AllowedListed(()),
            id="a grant on an item no longer registered is not listed",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=ITEMS),
            ListAllowed("billing", ANA, "invoice:edit", "invoice", limit=2),
            AllowedListed(("1", "2"), "2"),
            id="a long list comes in pages, each saying where the next starts",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=ITEMS),
            ListAllowed("billing", ANA, "invoice:edit", "invoice", after="2", limit=2),
            AllowedListed(("3",)),
            id="the last page says there is no next",
        ),
        pytest.param(
            dict(
                people=[a_person()],
                resources=ITEMS,
                grants=[a_grant(resource=ONE), a_grant(resource=THREE)],
                relations=FakeRelations([a_grant(resource=THREE)]),
            ),
            ListAllowed("billing", ANA, "invoice:edit", "invoice", limit=1),
            AllowedListed((), "1"),
            id="a page may hold fewer items than asked and still say where the next starts",
        ),
        pytest.param(
            dict(resources=ITEMS),
            ListAllowed("billing", ANA, "invoice:edit", "invoice", limit=0),
            Rejected("A page holds 1 to 100 items."),
            id="an empty page is rejected",
        ),
        pytest.param(
            dict(resources=ITEMS),
            ListAllowed("billing", ANA, "invoice:edit", "invoice", limit=101),
            Rejected("A page holds 1 to 100 items."),
            id="a page over a hundred items is rejected",
        ),
        pytest.param(
            dict(resources=ITEMS),
            ListAllowed("billing", ANA, "invoice:edit", "invoice", after="a b"),
            Rejected("A resource ID is 1 to 128 letters, digits or _ - . @ | =."),
            id="a place that is no item ID is rejected",
        ),
        pytest.param(
            dict(resources=ITEMS),
            ListAllowed("billing", ANA, "invoice:edit", "order"),
            Rejected(NOT_A_TYPE),
            id="an undeclared type is rejected",
        ),
        pytest.param(
            dict(resources=ITEMS),
            ListAllowed("billing", ANA, "report:view", "invoice"),
            Rejected(NOT_A_TYPE),
            id="a permission of another type is rejected",
        ),
        pytest.param(
            dict(resources=ITEMS),
            ListAllowed("billing", ANA, "invoice:delete", "invoice"),
            Rejected(NOT_A_TYPE),
            id="an undeclared action is rejected",
        ),
        pytest.param(
            dict(catalogs=[a_catalog(disabled=True)], people=[a_person(roles=("member", "editor"))], resources=ITEMS),
            EDITABLE,
            Rejected("The app is disabled."),
            id="a disabled app gets no answer",
        ),
        pytest.param({}, ListAllowed("reports", ANA, "invoice:edit", "invoice"), Rejected("The app does not exist."), id="an unknown app"),
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))], resources=ITEMS, relations=FakeRelations(down=True)),
            EDITABLE,
            Unreachable(),
            id="a permission store that is down gives no answer",
        ),
        pytest.param(
            dict(resources=ITEMS, directory=FakeDirectory(down=True)),
            EDITABLE,
            Unreachable(),
            id="an identity system that is down gives no answer",
        ),
        pytest.param(
            dict(
                catalogs=[a_catalog(), a_catalog("reports")],
                people=[a_person(roles=("member", "editor"))],
                records=records_of("billing", ITEMS, [a_grant(resource=ONE)]),
            ),
            ListAllowed("reports", ANA, "invoice:edit", "invoice"),
            AllowedListed(()),
            id="another app's items and grants are never listed",
        ),
        pytest.param(
            dict(
                catalogs=[a_catalog(), a_catalog("reports")],
                people=[a_person(roles=("member", "editor"))],
                records=records_of("reports", [THREE]),
            ),
            EDITABLE,
            AllowedListed(()),
            id="an item of the same ID in another app is not this app's",
        ),
    ],
)
def test_list_allowed(given, when, then):
    assert controller(**given).list_allowed(when) == then


def walk(access, command):
    """Every page, from the first until one names no next."""
    found, page = [], access.list_allowed(command)
    found += page.resource_ids
    while page.next is not None:
        page = access.list_allowed(
            ListAllowed(command.app, command.user, command.permission, command.resource_type, page.next, command.limit)
        )
        found += page.resource_ids
    return found


def checked(access, user, permission, resources):
    return [r.id for r in resources if access.check(Check("billing", user, permission, r)) == Allowed()]


MANY = [Resource("invoice", f"{number:03}") for number in range(25)]
STATES = [
    pytest.param([a_person(roles=("member", "editor"))], [], id="an app-wide role"),
    pytest.param([a_person(roles=("member", "viewer"))], [a_grant(resource=r) for r in MANY[::3]], id="an app-wide role and grants"),
    pytest.param([a_person()], [a_grant(resource=r) for r in MANY[::4]], id="item grants"),
    pytest.param([a_person()], [a_grant(resource=r, role="viewer") for r in MANY[::2]], id="item grants of a lesser role"),
    pytest.param([a_person(roles=("editor",))], [a_grant(resource=r) for r in MANY], id="a non-member with roles and grants"),
    pytest.param([a_person(enabled=False, roles=("member", "editor"))], [a_grant(resource=r) for r in MANY], id="a disabled account"),
    pytest.param([], [a_grant(resource=r) for r in MANY], id="an unknown account with grants left on record"),
    pytest.param(
        [a_person(roles=("member", "editor", "made_by_hand"))], [a_grant(user=BO, resource=r) for r in MANY], id="someone else's grants"
    ),
]


@pytest.mark.parametrize("people, grants", STATES)
@pytest.mark.parametrize("permission", ["invoice:view", "invoice:edit", "invoice:void"])
@pytest.mark.parametrize("limit", [1, 2, 7, 100])
def test_the_list_holds_exactly_the_items_a_check_allows(people, grants, permission, limit):
    access = controller(people=people, resources=MANY, grants=grants)
    listed = walk(access, ListAllowed("billing", ANA, permission, "invoice", limit=limit))
    assert listed == checked(access, ANA, permission, MANY)


def test_the_list_agrees_with_check_as_roles_grants_and_items_change():
    access = controller(people=[a_person()], resources=MANY)
    command = ListAllowed("billing", ANA, "invoice:edit", "invoice", limit=4)
    steps = [
        GrantRole("billing", MANY[5], ANA, "editor"),
        GrantRole("billing", MANY[9], ANA, "viewer"),
        AddRoles("billing", ANA, ("editor",)),
        RemoveRoles("billing", ANA, ("editor",)),
        DeleteResource("billing", MANY[5]),
        RegisterResource("billing", Resource("invoice", "100")),
        GrantRole("billing", Resource("invoice", "100"), ANA, "editor"),
        RevokeRole("billing", Resource("invoice", "100"), ANA, "editor"),
        GrantRole("billing", MANY[7], ANA, "editor"),
        RemoveRoles("billing", ANA, ("member",)),
    ]
    items, seen = [*MANY, Resource("invoice", "100")], []
    for step in steps:
        assert controller_change(access, step) == Done()
        seen.append(walk(access, command))
        assert seen[-1] == checked(access, ANA, "invoice:edit", items)
    assert seen == [["005"], ["005"], [r.id for r in MANY], ["005"], [], [], ["100"], [], ["007"], []]


def controller_change(access, step):
    return {
        GrantRole: access.grant,
        RevokeRole: access.revoke,
        AddRoles: access.add_roles,
        RemoveRoles: access.remove_roles,
        DeleteResource: access.delete_resource,
        RegisterResource: access.register_resource,
    }[type(step)](step)


def test_a_page_reads_the_person_from_the_short_lived_answers_and_only_their_declared_roles():
    directory, relations = FakeDirectory([a_person(roles=("member", "editor", "made_by_hand"))]), FakeRelations()
    access = controller(directory=directory, resources=MANY, relations=relations)
    access.list_allowed(EDITABLE)
    assert (directory.asked_fresh, relations.held) == ([False], {"member", "editor"})


def test_a_page_asks_the_permission_store_about_no_more_items_than_it_holds():
    relations = FakeRelations()
    access = controller(people=[a_person(roles=("member", "editor"))], resources=MANY, relations=relations)
    access.list_allowed(ListAllowed("billing", ANA, "invoice:edit", "invoice", limit=7))
    assert relations.asked == [tuple(MANY[:7])]
