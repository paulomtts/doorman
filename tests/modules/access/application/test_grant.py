"""Use case: an app grants a person a role on one item."""

import pytest

from app.modules.access.contract import (
    AddRoles,
    DeleteResource,
    Done,
    GrantRole,
    Invite,
    Invited,
    RegisterResource,
    Rejected,
    RemoveRoles,
    Resource,
    RevokeRole,
    Unreachable,
)
from tests.fakes.access import FakeDirectory, FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, INVOICE, a_grant, a_person

GIVEN = dict(people=[a_person()], resources=[INVOICE])
EDITOR = GrantRole("billing", INVOICE, ANA, "editor")


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(GIVEN, EDITOR, Done(), id="a member is granted a role on an item"),
        pytest.param(
            dict(people=[a_person(roles=())], resources=[INVOICE]),
            EDITOR,
            Rejected("The person is not a member of the app."),
            id="a non-member is rejected",
        ),
        pytest.param(
            dict(resources=[INVOICE]), EDITOR, Rejected("The person is not a member of the app."), id="an unknown account is rejected"
        ),
        pytest.param(dict(people=[a_person()]), EDITOR, Rejected("The resource is not registered."), id="an unknown item is rejected"),
        pytest.param(
            GIVEN,
            GrantRole("billing", INVOICE, ANA, "member"),
            Rejected("The role 'member' permits nothing on 'invoice'."),
            id="a role that permits nothing there is rejected",
        ),
        pytest.param(
            GIVEN,
            GrantRole("billing", Resource("contract", "1"), ANA, "editor"),
            Rejected("The app has no such resource type or action."),
            id="an undeclared type is rejected",
        ),
        pytest.param(dict(**GIVEN, relations=FakeRelations(down=True)), EDITOR, Unreachable(), id="a permission store that is down"),
    ],
)
def test_grant(given, when, then):
    assert controller(**given).grant(when) == then


def test_a_grant_looks_at_the_person_afresh():
    directory = FakeDirectory([a_person()])
    assert controller(directory=directory, resources=[INVOICE]).grant(EDITOR) == Done()
    assert directory.asked_fresh == [True]


def test_a_grant_is_recorded_before_it_takes_effect():
    records = FakeRecords([INVOICE])
    controller(people=[a_person()], records=records, relations=FakeRelations(down=True)).grant(EDITOR)
    assert records.grants == {("billing", a_grant())}


class Locked:
    """A fake that refuses any call made without the app's lock."""

    def __init__(self, inner, locks):
        self._inner, self._locks = inner, locks

    def __getattr__(self, name):
        method = getattr(self._inner, name)

        def call(*args, **kwargs):
            assert "billing" in self._locks.held, name
            return method(*args, **kwargs)

        return call


@pytest.mark.parametrize(
    "name, command",
    [
        pytest.param("register_resource", RegisterResource("billing", INVOICE), id="registering an item"),
        pytest.param("delete_resource", DeleteResource("billing", INVOICE), id="deleting an item"),
        pytest.param("grant", EDITOR, id="granting"),
        pytest.param("revoke", RevokeRole("billing", INVOICE, ANA, "editor"), id="revoking"),
        pytest.param("invite", Invite("billing", "new@example.com"), id="inviting"),
        pytest.param("add_roles", AddRoles("billing", ANA, ("editor",)), id="adding a role"),
        pytest.param("remove_roles", RemoveRoles("billing", ANA, ("member",)), id="removing a person"),
    ],
)
def test_every_change_reads_and_writes_under_the_apps_lock(name, command):
    locks = FakeLocks()
    apps = controller(
        directory=Locked(FakeDirectory([a_person()]), locks),
        records=Locked(FakeRecords([INVOICE], [a_grant()]), locks),
        relations=Locked(FakeRelations([a_grant()]), locks),
        locks=locks,
    )
    assert type(getattr(apps, name)(command)) in (Done, Invited)
    assert locks.taken == ["billing"]
