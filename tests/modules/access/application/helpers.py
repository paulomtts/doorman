from app.kernel.errors import Unavailable
from app.modules.access.application.controller import AccessController
from app.modules.access.application.services.grants_service import GrantsService
from app.modules.access.application.services.membership_service import MembershipService
from tests.fakes.access import FakeCatalogs, FakeDirectory, FakeQuotas, FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.builders import a_catalog


def controller(
    people=(), emails=None, resources=(), grants=(), directory=None, records=None, relations=None, locks=None, catalogs=None, quotas=None
):
    catalogs = FakeCatalogs(catalogs or [a_catalog()])
    directory = directory or FakeDirectory(people, emails)
    records = records or FakeRecords(resources, grants)
    relations = relations or FakeRelations(grants)
    locks = locks or FakeLocks()
    return AccessController(
        MembershipService(catalogs, directory, records, relations, locks, quotas or FakeQuotas()),
        GrantsService(catalogs, directory, records, relations, locks),
    )


class World:
    """One app's state in fakes, with a controller over it, so a call with lists and the single calls it stands for
    can be made on two worlds built alike and their states compared."""

    def __init__(self, people=(), emails=None, resources=(), grants=(), catalogs=None, locks=None):
        self.directory = FakeDirectory(people, emails)
        self.records = FakeRecords(resources, grants)
        self.relations = FakeRelations(grants)
        self.locks = locks or FakeLocks()
        self.access = controller(
            directory=self.directory, records=self.records, relations=self.relations, locks=self.locks, catalogs=catalogs
        )

    def state(self):
        roles = {user: frozenset(person.roles) for user, person in self.directory.people.items()}
        return set(self.records.resources), set(self.records.grants), set(self.relations.tuples), roles, len(self.directory.emailed)


WRITES = frozenset({"add_resource", "remove_resource", "remove_resources", "add_grant", "remove_grant", "write", "delete"})
WRITES_TO_ACCOUNTS = frozenset({"create", "add_roles", "remove_roles", "send_setup"})


class WritesLocked:
    """A fake whose changing calls fail unless the app's lock is held. Reads may come first, unlocked, as the checks
    of a call with lists do."""

    def __init__(self, inner, locks):
        self._inner, self._locks = inner, locks

    def __getattr__(self, name):
        method = getattr(self._inner, name)
        if name not in WRITES | WRITES_TO_ACCOUNTS:
            return method

        def call(*args, **kwargs):
            assert "billing" in self._locks.held, name
            return method(*args, **kwargs)

        return call


class FailsAfter:
    """A fake whose call `name` succeeds `times` times, then fails as a dependency that is down, or with `error`: a
    `RuntimeError` stands for Postgres failing, or any error doorman does not expect."""

    def __init__(self, inner, name, times, error=Unavailable):
        self._inner, self._name, self._left, self._error = inner, name, times, error

    def __getattr__(self, name):
        method = getattr(self._inner, name)
        if name != self._name:
            return method

        def call(*args, **kwargs):
            if self._left == 0:
                raise self._error()
            self._left -= 1
            return method(*args, **kwargs)

        return call


class ChangesOnTake(FakeLocks):
    """On its `take`-th hold (counted from 1), the operator's `change` lands first, as if it came while the call
    waited: for instance, `lambda catalog: setattr(catalog, "disabled", True)`."""

    def __init__(self, catalog, take, change):
        super().__init__()
        self._catalog, self._take, self._change = catalog, take, change

    def hold(self, key):
        if len(self.taken) + 1 == self._take:
            self._change(self._catalog)
        return super().hold(key)


def outcome(call):
    """What a call answers: its result, or `RuntimeError` when that error leaves the controller, as Postgres failing
    does, and the route answers 500."""
    try:
        return call()
    except RuntimeError:
        return RuntimeError
