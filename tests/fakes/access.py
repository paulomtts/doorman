from app.kernel.errors import Unavailable
from app.modules.access.domain.errors import AddressUnavailable, TooManyInvitations
from app.modules.access.domain.person import Person
from app.modules.access.domain.published import Member


class FakeCatalogs:
    def __init__(self, catalogs=()):
        self.catalogs = {catalog.app: catalog for catalog in catalogs}

    def get(self, app):
        return self.catalogs.get(app)


class FakeDirectory:
    """`people` are accounts as the app sees them; `emails` maps an address to a user ID."""

    def __init__(self, people=(), emails=None, down=False, unavailable=()):
        """`unavailable` are addresses another account holds as its sign-in name: they cannot be invited."""
        self.people = {p.id: Person(p.id, p.enabled, p.activated, p.roles) for p in people}
        self.emails, self.down, self.unavailable = dict(emails or {}), down, set(unavailable)
        self.emailed, self.asked_fresh = [], []

    def find(self, email):
        self._up()
        return self.emails.get(email)

    def available(self, email):
        self._up()
        return email in self.emails or email not in self.unavailable

    def create(self, email):
        if email in self.unavailable:
            raise AddressUnavailable()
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

    def members(self, catalog):
        self._up()
        addresses = {user: email for email, user in self.emails.items()}
        held = ((p.id, catalog.declared(p.roles)) for p in self.people.values())
        return tuple(Member(id, addresses.get(id), tuple(sorted(roles))) for id, roles in held if roles)

    def _up(self):
        if self.down:
            raise Unavailable()


class FakeRecords:
    def __init__(self, resources=(), grants=()):
        """Grants are kept, and read back, in the order they were added."""
        self.resources = {("billing", resource) for resource in resources}
        self.in_order = dict.fromkeys(("billing", grant) for grant in grants)

    @property
    def grants(self):
        return set(self.in_order)

    def add_resource(self, app, resource):
        self.resources.add((app, resource))

    def has_resource(self, app, resource):
        return (app, resource) in self.resources

    def remove_resource(self, app, resource):
        self.resources.discard((app, resource))

    def remove_resources(self, app, resources):
        for resource in resources:
            for grant in self.grants_on(app, resource):
                self.remove_grant(app, grant)
            self.resources.discard((app, resource))

    def add_grant(self, app, grant):
        self.in_order[(app, grant)] = None

    def remove_grant(self, app, grant):
        self.in_order.pop((app, grant), None)

    def grants_on(self, app, resource):
        return tuple(g for a, g in self.in_order if a == app and g.resource == resource)

    def grants_of(self, app, user):
        return tuple(g for a, g in self.in_order if a == app and g.user == user)

    def every_grant(self, app):
        return tuple(g for a, g in self.in_order if a == app)

    def items(self, app, kind, after, limit):
        ids = sorted(r.id for a, r in self.resources if a == app and r.type == kind and (after is None or r.id > after))
        return tuple(ids[:limit])

    def granted_items(self, app, kind, user, roles, after, limit):
        registered = set(self.items(app, kind, after, len(self.resources)))
        granted = {g.resource.id for a, g in self.in_order if a == app and g.user == user and g.role in set(roles)}
        return tuple(sorted(registered & granted)[:limit])


class FakeRelations:
    """Answers as the real model does: an app-wide or item role that includes the permission. Like the real store, it
    cannot be asked about an action that no role includes."""

    def __init__(self, grants=(), down=False):
        self.tuples, self.down = set(grants), down
        self.held = frozenset()
        self.asked = []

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

    def allowed_among(self, catalog, user, held, action, resources):
        self._up()
        self.asked.append(tuple(resources))
        return frozenset(r for r in resources if self.allows(catalog, user, held, action, r))

    def allowed_actions(self, catalog, user, held, actions, resource):
        self._up()
        self.asked.append(tuple(actions))
        return frozenset(a for a in actions if self.allows(catalog, user, held, a, resource))

    def _up(self):
        if self.down:
            raise Unavailable()


class FakeQuotas:
    """Counts every limit and gives back as asked, all in the window `window`. A key starting with one of `refused` is
    refused, after `takes` daily counts have passed when that is given."""

    WINDOW = 1_767_225_600

    def __init__(self, refused=(), takes=None):
        self.refused, self.takes = tuple(refused), takes
        self.counted, self.taken, self.given_back = [], [], []

    def count(self, key, allowed, seconds):
        self.counted.append((key, allowed, seconds))
        if key.startswith(self.refused or ("\0",)):
            raise TooManyInvitations(60)

    def take(self, key, allowed, seconds):
        if key.startswith(self.refused or ("\0",)) and (self.takes is None or len(self.taken) >= self.takes):
            raise TooManyInvitations(60)
        self.taken.append((key, allowed, seconds))
        return self.WINDOW

    def give_back(self, key, window):
        self.given_back.append((key, window))

    def kept(self):
        """The daily counts taken and not given back, by key."""
        kept = [key for key, _, _ in self.taken]
        for key, _ in self.given_back:
            kept.remove(key)
        return sorted(kept)
