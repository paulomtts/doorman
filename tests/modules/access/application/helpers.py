from app.modules.access.application.controller import AccessController
from app.modules.access.application.services.grants_service import GrantsService
from app.modules.access.application.services.membership_service import MembershipService
from tests.fakes.access import FakeCatalogs, FakeDirectory, FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.builders import a_catalog


def controller(people=(), emails=None, resources=(), grants=(), directory=None, records=None, relations=None, locks=None, catalogs=None):
    catalogs = FakeCatalogs(catalogs or [a_catalog()])
    directory = directory or FakeDirectory(people, emails)
    records = records or FakeRecords(resources, grants)
    relations = relations or FakeRelations(grants)
    locks = locks or FakeLocks()
    return AccessController(
        MembershipService(catalogs, directory, records, relations, locks), GrantsService(catalogs, directory, records, relations, locks)
    )
