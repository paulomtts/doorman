from app.kernel.errors import Unavailable
from app.modules.access.domain.person import Person


class FakeCatalogs:
    def __init__(self, catalogs=()):
        self.catalogs = {catalog.app: catalog for catalog in catalogs}

    def get(self, app):
        return self.catalogs.get(app)


class FakeDirectory:
    """`people` are accounts as the app sees them; `emails` maps an address to a user ID."""

    def __init__(self, people=(), emails=None, down=False):
        self.people = {p.id: Person(p.id, p.enabled, p.activated, p.roles) for p in people}
        self.emails, self.down = dict(emails or {}), down
        self.emailed, self.asked_fresh = [], []

    def find(self, email):
        self._up()
        return self.emails.get(email)

    def create(self, email):
        user = f"user-{email}"
        self.emails[email] = user
        self.people[user] = Person(user, True, False, frozenset())
        return user

    def person(self, catalog, user, *, fresh=True):
        self._up()
        self.asked_fresh.append(fresh)
        return self.people.get(user)

    def add_roles(self, catalog, user, roles):
        self.people[user].roles |= frozenset(roles)

    def remove_roles(self, catalog, user, roles):
        self._up()
        self.people[user].roles -= frozenset(roles)

    def send_setup(self, catalog, user):
        self.emailed.append(user)

    def _up(self):
        if self.down:
            raise Unavailable()


class FakeRecords:
    def __init__(self, resources=(), grants=()):
        self.resources = {("billing", resource) for resource in resources}
        self.grants = {("billing", grant) for grant in grants}

    def add_resource(self, app, resource):
        self.resources.add((app, resource))

    def has_resource(self, app, resource):
        return (app, resource) in self.resources

    def remove_resource(self, app, resource):
        self.resources.discard((app, resource))

    def add_grant(self, app, grant):
        self.grants.add((app, grant))

    def remove_grant(self, app, grant):
        self.grants.discard((app, grant))

    def grants_on(self, app, resource):
        return tuple(g for a, g in self.grants if a == app and g.resource == resource)

    def grants_of(self, app, user):
        return tuple(g for a, g in self.grants if a == app and g.user == user)


class FakeRelations:
    """Answers as the real model does: an app-wide or item role that includes the permission. Like the real store, it
    cannot be asked about an action that no role includes."""

    def __init__(self, grants=(), down=False):
        self.tuples, self.down = set(grants), down
        self.held = frozenset()

    def write(self, catalog, grant):
        self._up()
        self.tuples.add(grant)

    def delete(self, catalog, grants):
        self._up()
        self.tuples -= set(grants)

    def allows(self, catalog, user, held, action, resource):
        self._up()
        permission = f"{resource.type}:{action}"
        if not catalog.is_granted_by_some_role(permission):
            raise Unavailable(f"The model has no relation for {permission}.")
        self.held = frozenset(held)
        roles = set(held) | {g.role for g in self.tuples if g.user == user and g.resource == resource}
        return any(permission in catalog.roles.get(role, ()) for role in roles)

    def _up(self):
        if self.down:
            raise Unavailable()
