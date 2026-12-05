from collections.abc import Iterator
from contextlib import contextmanager, nullcontext

from app.kernel.locks import Locks
from app.modules.access.application.logic.catalogs import known, open_to
from app.modules.access.application.logic.changes import bounded, part_way
from app.modules.access.application.ports.catalogs import Catalogs
from app.modules.access.application.ports.directory import Directory
from app.modules.access.application.ports.records import Records
from app.modules.access.application.ports.relations import Relations
from app.modules.access.contract import GrantView
from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.errors import InvalidPermissions, ItemTaken, NotMember, UnknownResource
from app.modules.access.domain.grant import Grant
from app.modules.access.domain.page import Page
from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import MOST_PERMISSIONS, UserId


class GrantsService:
    """Every change holds the app's lock, so a deletion or removal cannot miss a grant being written."""

    def __init__(self, catalogs: Catalogs, directory: Directory, records: Records, relations: Relations, locks: Locks):
        self._catalogs, self._directory = catalogs, directory
        self._records, self._relations, self._locks = records, relations, locks

    def register(self, app: str, resource: Resource, issued_at: int) -> None:
        with self._locks.hold(app):
            open_to(self._catalogs.get(app), issued_at).require_type(resource.type)
            resource.check()
            self._records.add_resource(app, resource)

    def delete_resource(self, app: str, resource: Resource, issued_at: int) -> None:
        with self._locks.hold(app):
            catalog = self._registered(open_to(self._catalogs.get(app), issued_at), resource)
            grants = self._records.grants_on(app, resource)
            self._relations.delete(catalog, grants)
            for grant in grants:
                self._records.remove_grant(app, grant)
            self._records.remove_resource(app, resource)

    def grant(self, app: str, resource: Resource, user: UserId, role: str, issued_at: int) -> None:
        """Recorded before it takes effect: a failure in between leaves no access that the record does not show."""
        with self._locks.hold(app):
            catalog = self._registered(open_to(self._catalogs.get(app), issued_at), resource)
            catalog.require_item_role(role, resource.type)
            self._member(catalog, user)
            self._write(catalog, Grant(resource, user, role))

    def revoke(self, app: str, resource: Resource, user: UserId, role: str, issued_at: int) -> None:
        with self._locks.hold(app):
            catalog = self._registered(open_to(self._catalogs.get(app), issued_at), resource)
            catalog.require_item_role(role, resource.type)
            grant = Grant(resource, user, role)
            self._relations.delete(catalog, (grant,))
            self._records.remove_grant(app, grant)

    def register_each(self, app: str, kind: str, ids: tuple[str, ...], owner: UserId | None, role: str | None, issued_at: int) -> None:
        """Registers each item as `register` would, and with an `owner`, grants them `role` on each as `grant` would.
        An item that is already registered goes to the owner only if nobody holds a role on it (an earlier call left
        it part-way) or the owner already holds that role; any other refuses the whole call with `ItemTaken`, so an app
        cannot hand someone an item that is another's. Everything is checked first; then the app's lock is held for one
        item at a time, everything checked again under it, so a long list never keeps the app's other changes waiting
        for more than one item. The writes are repeatable, so the same call sent again after a failure part-way only
        finishes it."""
        resources = tuple(Resource(kind, id) for id in dict.fromkeys(ids))
        bounded(len(resources))
        self._registrable(app, kind, resources, owner, role, issued_at)
        done: list[str] = []
        for resource in resources:
            with self._turn(app, done):
                catalog = self._registrable(app, kind, (resource,), owner, role, issued_at)
                with part_way(done, writing=True):
                    self._records.add_resource(app, resource)
                    if owner is not None:
                        self._write(catalog, Grant(resource, owner, role or ""))
            done.append(resource.id)

    def delete_each(self, app: str, kind: str, ids: tuple[str, ...], issued_at: int) -> None:
        """Deletes each item as `delete_resource` would, under one hold of the app's lock: every item must be registered,
        or none is deleted. Their grants leave the permission store first, then doorman's records of the items and their
        grants go in one transaction, so a failure leaves every item registered and the same call can be sent again.
        The one hold keeps the app's other changes waiting for the whole list. An empty list reads only the app, without
        the lock, and changes nothing."""
        resources = tuple(Resource(kind, id) for id in dict.fromkeys(ids))
        bounded(len(resources))
        if not resources:
            open_to(self._catalogs.get(app), issued_at)
            return
        with self._locks.hold(app):
            catalog = open_to(self._catalogs.get(app), issued_at)
            for resource in resources:
                self._registered(catalog, resource)
            grants = tuple(grant for resource in resources for grant in self._records.grants_on(app, resource))
            with part_way([], writing=True):
                self._relations.delete(catalog, grants)
                self._records.remove_resources(app, resources)

    def grant_each(self, app: str, resource: Resource, users: tuple[UserId, ...], roles: tuple[str, ...], issued_at: int) -> None:
        """Grants every role to every person on one item, as `grant` would one at a time. Every person and role is
        checked first; then the app's lock is held for one person at a time, each checked again as `grant` checks, so a
        long list never keeps the app's other changes waiting for more than one person's grants. Grants are
        repeatable: sent again after a failure part-way, the call only finishes."""
        users, roles = tuple(dict.fromkeys(users)), tuple(dict.fromkeys(roles))
        bounded(len(users) * len(roles))
        catalog = self._registered(open_to(self._catalogs.get(app), issued_at), resource)
        for role in roles:
            catalog.require_item_role(role, resource.type)
        if not (users and roles):
            return
        if len(users) > 1:
            for user in users:
                self._member(catalog, user)
        done: list[str] = []
        with part_way(done):
            for user in users:
                with self._locks.hold(app):
                    catalog = self._registered(open_to(self._catalogs.get(app), issued_at), resource)
                    for role in roles:
                        catalog.require_item_role(role, resource.type)
                    self._member(catalog, user)
                    with part_way(done, writing=True):
                        for role in roles:
                            self._write(catalog, Grant(resource, user, role))
                done.append(user)

    def revoke_each(self, app: str, resource: Resource, users: tuple[UserId, ...], roles: tuple[str, ...], issued_at: int) -> None:
        """Takes every role from every person on one item, as `revoke` would, under one hold of the app's lock: the
        effects go in one call to the permission store, then the records. Revoking is repeatable. With no people or no
        roles, the same checks are read without the lock, and nothing changes."""
        users, roles = tuple(dict.fromkeys(users)), tuple(dict.fromkeys(roles))
        bounded(len(users) * len(roles))
        with self._locks.hold(app) if users and roles else nullcontext():
            catalog = self._registered(open_to(self._catalogs.get(app), issued_at), resource)
            for role in roles:
                catalog.require_item_role(role, resource.type)
            grants = tuple(Grant(resource, user, role) for user in users for role in roles)
            if not grants:
                return
            done: list[str] = []
            with part_way(done, writing=True):
                self._relations.delete(catalog, grants)
                for grant in grants:
                    self._records.remove_grant(app, grant)
                    done.append(grant.user)

    def allows(self, app: str, user: UserId, permission: str, resource: Resource) -> bool:
        catalog = self._registered(known(self._catalogs.get(app)), resource)
        action = catalog.action_of(permission, resource.type)
        person = self._directory.person(catalog, user, fresh=False)
        if person is None or not person.may_act() or not catalog.is_granted_by_some_role(permission):
            return False
        return self._relations.allows(catalog, user, catalog.declared(person.roles), action, resource)

    def allows_each(self, app: str, user: UserId, permissions: tuple[str, ...], resource: Resource) -> tuple[tuple[str, bool], ...]:
        """Each permission, once, in the order given, with what `allows` would answer for it, decided the same way step
        by step and with one question to the permission store. One permission `allows` would refuse refuses them all."""
        asked = tuple(dict.fromkeys(permissions))
        if not 1 <= len(asked) <= MOST_PERMISSIONS:
            raise InvalidPermissions()
        catalog = self._registered(known(self._catalogs.get(app)), resource)
        actions = {permission: catalog.action_of(permission, resource.type) for permission in asked}
        person = self._directory.person(catalog, user, fresh=False)
        if person is None or not person.may_act():
            return tuple((permission, False) for permission in asked)
        askable = tuple(actions[permission] for permission in asked if catalog.is_granted_by_some_role(permission))
        held = catalog.declared(person.roles)
        allowed = self._relations.allowed_actions(catalog, user, held, askable, resource) if askable else frozenset()
        return tuple((permission, actions[permission] in allowed) for permission in asked)

    def allowed(self, app: str, user: UserId, permission: str, page: Page) -> tuple[tuple[str, ...], str | None]:
        """The page of the app's registered items of one type on which `allows` would say yes, and where the next page
        starts. Decided as `allows` decides, step by step, with the same short-lived answer about the person; each item
        found is then put to the permission store as a check would put it, so a grant on record without effect is left
        out. The items are found in doorman's record, which never shows less than the store holds: every registered item
        for someone holding an app-wide role that includes the permission, otherwise those with a grant of such a role.
        A page asks the store about at most `page.limit` items. Read only, so it takes no lock."""
        catalog = known(self._catalogs.get(app))
        catalog.require_type(page.kind)
        action = catalog.action_of(permission, page.kind)
        page.check()
        person = self._directory.person(catalog, user, fresh=False)
        if person is None or not person.may_act() or not catalog.is_granted_by_some_role(permission):
            return (), None
        held, granting = catalog.declared(person.roles), catalog.roles_granting(permission)
        if held & granting:
            found = self._records.items(app, page.kind, page.after, page.wanted)
        else:
            found = self._records.granted_items(app, page.kind, user, granting, page.after, page.wanted)
        ids, following = page.cut(found)
        allowed = self._relations.allowed_among(catalog, user, held, action, tuple(Resource(page.kind, id) for id in ids))
        return tuple(id for id in ids if Resource(page.kind, id) in allowed), following

    def listed(self, app: str) -> tuple[GrantView, ...]:
        """Read only, so it takes no lock."""
        known(self._catalogs.get(app))
        views = (GrantView(g.resource.type, g.resource.id, g.user, g.role) for g in self._records.every_grant(app))
        return tuple(sorted(views, key=lambda view: (view.resource_type, view.resource_id, view.user_id, view.role)))

    @contextmanager
    def _turn(self, app: str, done: list[str]) -> Iterator[None]:
        """One entry's changes, under the app's lock, inside `part_way`. The lock not had changes nothing, so before
        any entry is done that is reported as it always is."""
        with part_way(done) if done else nullcontext(), self._locks.hold(app), part_way(done):
            yield

    def _registrable(
        self, app: str, kind: str, resources: tuple[Resource, ...], owner: UserId | None, role: str | None, issued_at: int
    ) -> Catalog:
        catalog = open_to(self._catalogs.get(app), issued_at)
        catalog.require_type(kind)
        for resource in resources:
            resource.check()
        if owner is None:
            return catalog
        catalog.require_item_role(role or "", kind)
        self._member(catalog, owner)
        for resource in resources:
            grants = self._records.grants_on(app, resource)
            if grants and Grant(resource, owner, role or "") not in grants:
                raise ItemTaken()
        return catalog

    def _member(self, catalog: Catalog, user: UserId) -> None:
        """Read fresh: a grant goes only to someone who is a member now."""
        person = self._directory.person(catalog, user)
        if person is None:
            raise NotMember()
        person.require_member()

    def _write(self, catalog: Catalog, grant: Grant) -> None:
        """Recorded before it takes effect: a failure in between leaves no access that the record does not show."""
        self._records.add_grant(catalog.app, grant)
        self._relations.write(catalog, grant)

    def _registered(self, catalog: Catalog, resource: Resource) -> Catalog:
        catalog.require_type(resource.type)
        if not self._records.has_resource(catalog.app, resource):
            raise UnknownResource()
        return catalog
