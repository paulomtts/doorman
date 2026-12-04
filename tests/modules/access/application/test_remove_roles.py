"""Use case: an app takes roles away, or removes a person."""

import pytest

from app.modules.access.contract import Done, Rejected, RemoveRoles, Resource, Unreachable, UserId
from tests.fakes.access import FakeDirectory, FakeRecords, FakeRelations
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, INVOICE, a_grant, a_person


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(people=[a_person(roles=("member", "editor"))]), RemoveRoles("billing", ANA, ("editor",)), Done(), id="a role is removed"
        ),
        pytest.param({}, RemoveRoles("billing", ANA, ("member",)), Done(), id="an unknown account has nothing to remove"),
        pytest.param(
            dict(people=[a_person(roles=())]),
            RemoveRoles("billing", ANA, ("member",)),
            Done(),
            id="a stranger to the app has nothing to remove",
        ),
        pytest.param(
            dict(people=[a_person()]),
            RemoveRoles("billing", ANA, ("../x",)),
            Rejected("The app has no role: ../x."),
            id="an undeclared role is rejected",
        ),
        pytest.param(
            dict(directory=FakeDirectory(down=True)),
            RemoveRoles("billing", ANA, ("member",)),
            Unreachable(),
            id="an identity system that is down is reported",
        ),
    ],
)
def test_remove_roles(given, when, then):
    assert controller(**given).remove_roles(when) == then


def test_removing_member_takes_every_role_and_item_grant():
    directory = FakeDirectory([a_person(roles=("member", "editor"))])
    records, relations = FakeRecords([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    apps = controller(directory=directory, records=records, relations=relations)
    assert apps.remove_roles(RemoveRoles("billing", ANA, ("member",))) == Done()
    assert (directory.people[ANA].roles, records.grants, relations.tuples) == (frozenset(), set(), set())


VOID_REPORT = a_grant(resource=Resource("report", "1"), role="viewer")
SOMEONE_ELSES = a_grant(user=UserId("00000000-0000-0000-0000-00000000000b"))


def test_removing_a_person_removes_all_their_item_grants_and_nobody_elses():
    grants = [a_grant(), VOID_REPORT, SOMEONE_ELSES]
    records, relations = FakeRecords([INVOICE], grants), FakeRelations(grants)
    controller(people=[a_person()], records=records, relations=relations).remove_roles(RemoveRoles("billing", ANA, ("member",)))
    assert records.grants == {("billing", SOMEONE_ELSES)}
    assert relations.tuples == {SOMEONE_ELSES}


def test_removing_another_role_keeps_item_grants():
    records, relations = FakeRecords([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    people = [a_person(roles=("member", "editor"))]
    controller(people=people, records=records, relations=relations).remove_roles(RemoveRoles("billing", ANA, ("editor",)))
    assert (records.grants, relations.tuples) == ({("billing", a_grant())}, {a_grant()})


def test_a_removal_that_cannot_delete_grants_leaves_the_person_a_member_with_the_record():
    directory, records = FakeDirectory([a_person()]), FakeRecords([INVOICE], [a_grant()])
    apps = controller(directory=directory, records=records, relations=FakeRelations([a_grant()], down=True))
    assert apps.remove_roles(RemoveRoles("billing", ANA, ("member",))) == Unreachable()
    assert (directory.people[ANA].roles, records.grants) == ({"member"}, {("billing", a_grant())})


def test_a_leftover_role_without_membership_can_still_be_removed():
    directory = FakeDirectory([a_person(roles=("editor",))])
    controller(directory=directory).remove_roles(RemoveRoles("billing", ANA, ("editor",)))
    assert (directory.people[ANA].roles, directory.asked_fresh) == (frozenset(), [True])
