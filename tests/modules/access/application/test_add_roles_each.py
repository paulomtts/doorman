"""Use case: an app gives one member several roles in one call, the list form of giving a role."""

import pytest

from app.modules.access.contract import AddRoles, Done, PartlyDone, Rejected, Unreachable
from app.modules.access.domain.errors import PART_WAY
from tests.fakes.access import FakeDirectory
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import ChangesOnTake, FailsAfter, controller
from tests.modules.access.builders import ANA, a_catalog, a_person

PEOPLE = [a_person()]
GIVING = AddRoles("billing", ANA, ("editor", "viewer"))
STOPPED = PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ())


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(people=PEOPLE), GIVING, Done(), id="the roles are given"),
        pytest.param(dict(people=[a_person(roles=())]), GIVING, Rejected("The person is not a member of the app."), id="a non-member"),
        pytest.param(
            dict(people=PEOPLE),
            AddRoles("billing", ANA, ("editor", "owner")),
            Rejected("The app has no role: owner."),
            id="an undeclared role",
        ),
        pytest.param(dict(people=PEOPLE, locks=FakeLocks(busy=True)), GIVING, Unreachable(), id="the app's lock cannot be had"),
        pytest.param(
            dict(directory=FakeDirectory(PEOPLE, down=True)), GIVING, Unreachable(), id="the identity system down before the write"
        ),
        pytest.param(
            dict(directory=FailsAfter(FakeDirectory(PEOPLE), "add_roles", 0)),
            GIVING,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the identity system down on the write",
        ),
        pytest.param(
            dict(directory=FailsAfter(FakeDirectory(PEOPLE), "add_roles", 0, RuntimeError)),
            GIVING,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="an unexpected error on the write",
        ),
    ],
)
def test_add_roles_each(given, when, then):
    assert controller(**given).add_roles_each(when) == then


def test_a_disable_that_came_while_the_call_waited_is_refused_plainly():
    catalog = a_catalog()
    locks = ChangesOnTake(catalog, 1, lambda c: setattr(c, "disabled", True))
    assert controller(people=PEOPLE, catalogs=[catalog], locks=locks).add_roles_each(GIVING) == Rejected("The app is disabled.")


def test_an_unexpected_error_on_the_write_is_still_logged_with_its_cause(caplog):
    controller(directory=FailsAfter(FakeDirectory(PEOPLE), "add_roles", 0, RuntimeError)).add_roles_each(GIVING)
    assert [record.exc_info[0] for record in caplog.records if record.exc_info] == [RuntimeError]


def test_sent_again_after_a_failure_on_the_write_the_call_finishes():
    directory = FakeDirectory(PEOPLE)
    assert controller(directory=FailsAfter(directory, "add_roles", 0)).add_roles_each(GIVING) == STOPPED
    assert controller(directory=directory).add_roles_each(GIVING) == Done()
    assert directory.people[ANA].roles == {"member", "editor", "viewer"}


def test_the_single_form_keeps_its_plain_answer_when_the_write_fails():
    directory = FailsAfter(FakeDirectory(PEOPLE), "add_roles", 0)
    assert controller(directory=directory).add_roles(AddRoles("billing", ANA, ("editor",))) == Unreachable()
