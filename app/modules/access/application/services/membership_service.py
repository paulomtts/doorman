from collections.abc import Iterable

from app.kernel.locks import Locks
from app.kernel.logic.roles import MEMBER
from app.modules.access.application.logic.catalogs import known
from app.modules.access.application.ports.catalogs import Catalogs
from app.modules.access.application.ports.directory import Directory
from app.modules.access.application.ports.records import Records
from app.modules.access.application.ports.relations import Relations
from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.email import Email
from app.modules.access.domain.errors import NotMember
from app.modules.access.domain.person import Person
from app.modules.access.domain.values import UserId


class MembershipService:
    """Every change holds the app's lock, so a removal cannot run between another change's check and its write."""

    def __init__(self, catalogs: Catalogs, directory: Directory, records: Records, relations: Relations, locks: Locks):
        self._catalogs, self._directory = catalogs, directory
        self._records, self._relations, self._locks = records, relations, locks

    def invite(self, app: str, email: str, roles: Iterable[str]) -> UserId:
        """Only an account that never finished its setup is emailed, so an invitation cannot touch an active one."""
        roles = tuple(roles)
        address = Email(email).address
        with self._locks.hold(app):
            catalog = known(self._catalogs.get(app))
            catalog.require_roles(roles)
            user = self._directory.find(address) or self._directory.create(address)
            self._directory.add_roles(catalog, user, dict.fromkeys((MEMBER, *roles)))
            if self._person(catalog, user).awaits_setup():
                self._directory.send_setup(catalog, user)
        return user

    def add_roles(self, app: str, user: UserId, roles: Iterable[str]) -> None:
        roles = tuple(roles)
        with self._locks.hold(app):
            catalog = known(self._catalogs.get(app))
            catalog.require_roles(roles)
            self._person(catalog, user).require_member()
            self._directory.add_roles(catalog, user, roles)

    def remove_roles(self, app: str, user: UserId, roles: Iterable[str]) -> None:
        """A stranger and an unknown ID both have nothing to remove, so the answer tells an app nothing about accounts.

        Removing `member` removes the person from the app: item grants go first, so a failure leaves them a member.
        """
        roles = tuple(roles)
        with self._locks.hold(app):
            catalog = known(self._catalogs.get(app))
            catalog.require_roles(roles)
            person = self._directory.person(catalog, user)
            if person is None or not person.roles:
                return
            if MEMBER in roles:
                grants = self._records.grants_of(app, user)
                self._relations.delete(catalog, grants)
                for grant in grants:
                    self._records.remove_grant(app, grant)
                roles = tuple(person.roles)
            self._directory.remove_roles(catalog, user, roles)

    def _person(self, catalog: Catalog, user: UserId) -> Person:
        person = self._directory.person(catalog, user)
        if person is None:
            raise NotMember()
        return person
