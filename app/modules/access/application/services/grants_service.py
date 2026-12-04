from app.kernel.locks import Locks
from app.modules.access.application.logic.catalogs import known
from app.modules.access.application.ports.catalogs import Catalogs
from app.modules.access.application.ports.directory import Directory
from app.modules.access.application.ports.records import Records
from app.modules.access.application.ports.relations import Relations
from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.errors import NotMember, UnknownResource
from app.modules.access.domain.grant import Grant
from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import UserId


class GrantsService:
    """Every change holds the app's lock, so a deletion or removal cannot miss a grant being written."""

    def __init__(self, catalogs: Catalogs, directory: Directory, records: Records, relations: Relations, locks: Locks):
        self._catalogs, self._directory = catalogs, directory
        self._records, self._relations, self._locks = records, relations, locks

    def register(self, app: str, resource: Resource) -> None:
        with self._locks.hold(app):
            known(self._catalogs.get(app)).require_type(resource.type)
            resource.check()
            self._records.add_resource(app, resource)

    def delete_resource(self, app: str, resource: Resource) -> None:
        with self._locks.hold(app):
            catalog = self._known(app, resource)
            grants = self._records.grants_on(app, resource)
            self._relations.delete(catalog, grants)
            for grant in grants:
                self._records.remove_grant(app, grant)
            self._records.remove_resource(app, resource)

    def grant(self, app: str, resource: Resource, user: UserId, role: str) -> None:
        """Recorded before it takes effect: a failure in between leaves no access that the record does not show."""
        with self._locks.hold(app):
            catalog = self._known(app, resource)
            catalog.require_item_role(role, resource.type)
            person = self._directory.person(catalog, user)
            if person is None:
                raise NotMember()
            person.require_member()
            grant = Grant(resource, user, role)
            self._records.add_grant(app, grant)
            self._relations.write(catalog, grant)

    def revoke(self, app: str, resource: Resource, user: UserId, role: str) -> None:
        with self._locks.hold(app):
            catalog = self._known(app, resource)
            catalog.require_item_role(role, resource.type)
            grant = Grant(resource, user, role)
            self._relations.delete(catalog, (grant,))
            self._records.remove_grant(app, grant)

    def allows(self, app: str, user: UserId, permission: str, resource: Resource) -> bool:
        catalog = self._known(app, resource)
        action = catalog.action_of(permission, resource.type)
        person = self._directory.person(catalog, user, fresh=False)
        if person is None or not person.may_act() or not catalog.is_granted_by_some_role(permission):
            return False
        return self._relations.allows(catalog, user, catalog.declared(person.roles), action, resource)

    def _known(self, app: str, resource: Resource) -> Catalog:
        catalog = known(self._catalogs.get(app))
        catalog.require_type(resource.type)
        if not self._records.has_resource(app, resource):
            raise UnknownResource()
        return catalog
