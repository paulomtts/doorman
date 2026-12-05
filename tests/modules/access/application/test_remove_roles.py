"""Use case: an app takes roles away, or removes a person."""

import pytest

from app.kernel.errors import Unavailable
from app.modules.access.contract import Done, Rejected, RemoveRoles, Resource, Unreachable, UserId
from tests.fakes.access import FakeDirectory, FakeRecords, FakeRelations
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, INVOICE, a_catalog, a_grant, a_person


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
        pytest.param(
            dict(people=[a_person()], catalogs=[a_catalog(disabled=True)]),
            RemoveRoles("billing", ANA, ()),
            Rejected("The app is disabled."),
            id="an empty list for a disabled app",
        ),
        pytest.param(
            dict(people=[a_person()], catalogs=[a_catalog(cut_off=1_000)]),
            RemoveRoles("billing", ANA, (), issued_at=1_000),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="an empty list with a token from before the cut-off",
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


@pytest.mark.parametrize(
    "people",
    [
        pytest.param([a_person(roles=())], id="membership removed by hand in the identity system"),
        pytest.param([], id="the account deleted"),
    ],
)
def test_removing_member_deletes_leftover_grants_whatever_the_identity_system_says(people):
    records, relations = FakeRecords([INVOICE], [a_grant(), SOMEONE_ELSES]), FakeRelations([a_grant(), SOMEONE_ELSES])
    apps = controller(people=people, records=records, relations=relations)
    assert apps.remove_roles(RemoveRoles("billing", ANA, ("member",))) == Done()
    assert (records.grants, relations.tuples) == ({("billing", SOMEONE_ELSES)}, {SOMEONE_ELSES})


class RecordsDown(FakeRecords):
    """Postgres fails once the first record is to be removed."""

    def remove_grant(self, app, grant):
        raise RuntimeError("the database is down")


class RolesStay(FakeDirectory):
    def remove_roles(self, catalog, user, roles):
        raise Unavailable()


def test_a_removal_the_identity_system_fails_leaves_a_member_without_item_grants():
    directory, records, relations = (
        RolesStay([a_person(roles=("member", "editor"))]),
        FakeRecords([INVOICE], [a_grant()]),
        FakeRelations([a_grant()]),
    )
    apps = controller(directory=directory, records=records, relations=relations)
    assert apps.remove_roles(RemoveRoles("billing", ANA, ("member",))) == Unreachable()
    assert (directory.people[ANA].roles, records.grants, relations.tuples) == ({"member", "editor"}, set(), set())


def test_a_removal_postgres_fails_part_way_keeps_the_record_and_the_member():
    directory, records, relations = FakeDirectory([a_person()]), RecordsDown([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    with pytest.raises(RuntimeError):
        controller(directory=directory, records=records, relations=relations).remove_roles(RemoveRoles("billing", ANA, ("member",)))
    assert (relations.tuples, records.grants, directory.people[ANA].roles) == (set(), {("billing", a_grant())}, {"member"})
