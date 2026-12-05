"""Use case: an app takes several roles from one person in one call, `member` among them removing the person."""

import pytest

from app.modules.access.contract import Done, PartlyDone, Rejected, RemoveRoles, Unreachable
from app.modules.access.domain.errors import PART_WAY
from tests.fakes.access import FakeDirectory, FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import FailsAfter, controller, outcome
from tests.modules.access.builders import ANA, INVOICE, a_catalog, a_grant, a_person

GIVEN = dict(people=[a_person(roles=("member", "editor"))], resources=[INVOICE], grants=[a_grant()])
LEAVING = RemoveRoles("billing", ANA, ("member", "editor"))
STOPPED = PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ())


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(GIVEN, LEAVING, Done(), id="the person is removed"),
        pytest.param(GIVEN, RemoveRoles("billing", ANA, ("editor",)), Done(), id="a role is removed"),
        pytest.param(GIVEN, RemoveRoles("billing", ANA, ("owner",)), Rejected("The app has no role: owner."), id="an undeclared role"),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(disabled=True)]),
            RemoveRoles("billing", ANA, ()),
            Rejected("The app is disabled."),
            id="an empty list for a disabled app",
        ),
        pytest.param(dict(**GIVEN, locks=FakeLocks(busy=True)), LEAVING, Unreachable(), id="the app's lock cannot be had"),
        pytest.param(
            dict(**GIVEN, directory=FakeDirectory(down=True)),
            RemoveRoles("billing", ANA, ("editor",)),
            Unreachable(),
            id="the identity system down before the write, without member",
        ),
        pytest.param(
            dict(GIVEN, directory=FailsAfter(FakeDirectory(GIVEN["people"]), "remove_roles", 0)),
            RemoveRoles("billing", ANA, ("editor",)),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the identity system down on the write, without member",
        ),
        pytest.param(
            dict(GIVEN, directory=FailsAfter(FakeDirectory(GIVEN["people"]), "remove_roles", 0, RuntimeError)),
            RemoveRoles("billing", ANA, ("editor",)),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="an unexpected error on the write, without member",
        ),
        pytest.param(
            dict(GIVEN, directory=FailsAfter(FakeDirectory(GIVEN["people"]), "remove_roles", 0)),
            LEAVING,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the identity system down once the grants were dropped",
        ),
        pytest.param(
            dict(GIVEN, records=FailsAfter(FakeRecords([INVOICE], [a_grant()]), "remove_grant", 0, RuntimeError)),
            LEAVING,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the database after the store acted",
        ),
    ],
)
def test_remove_roles_each(given, when, then):
    assert controller(**given).remove_roles_each(when) == then


def test_a_database_failure_before_any_write_is_left_as_it_is():
    records = FailsAfter(FakeRecords([INVOICE], [a_grant()]), "grants_of", 0, RuntimeError)
    assert outcome(lambda: controller(people=GIVEN["people"], records=records).remove_roles_each(LEAVING)) is RuntimeError


def test_sent_again_after_a_failure_part_way_the_call_finishes():
    directory, records, relations = FakeDirectory(GIVEN["people"]), FakeRecords([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    failing = controller(directory=FailsAfter(directory, "remove_roles", 0), records=records, relations=relations)
    assert failing.remove_roles_each(LEAVING) == STOPPED
    assert controller(directory=directory, records=records, relations=relations).remove_roles_each(LEAVING) == Done()
    assert (directory.people[ANA].roles, records.grants, relations.tuples) == (frozenset(), set(), set())


def test_an_unexpected_error_on_the_write_without_member_is_still_logged_with_its_cause(caplog):
    directory = FailsAfter(FakeDirectory(GIVEN["people"]), "remove_roles", 0, RuntimeError)
    controller(directory=directory).remove_roles_each(RemoveRoles("billing", ANA, ("editor",)))
    assert [record.exc_info[0] for record in caplog.records if record.exc_info] == [RuntimeError]


def test_sent_again_after_a_failure_on_the_write_without_member_the_call_finishes():
    directory = FakeDirectory(GIVEN["people"])
    taking = RemoveRoles("billing", ANA, ("editor",))
    assert controller(directory=FailsAfter(directory, "remove_roles", 0)).remove_roles_each(taking) == STOPPED
    assert controller(directory=directory).remove_roles_each(taking) == Done()
    assert directory.people[ANA].roles == {"member"}


def test_the_single_form_keeps_its_plain_answer_when_the_write_fails():
    directory = FailsAfter(FakeDirectory(GIVEN["people"]), "remove_roles", 0)
    assert controller(directory=directory).remove_roles(RemoveRoles("billing", ANA, ("editor",))) == Unreachable()
