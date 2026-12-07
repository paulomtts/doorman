import copy

from app.kernel.errors import Unavailable
from app.modules.apps.application.ports.identity import Credentials
from app.modules.apps.application.ports.token_verifier import Caller
from app.modules.apps.domain.errors import NameTaken


class FakeAppRepo:
    def __init__(self, apps=()):
        """Stores and hands out copies, as a database does: a change not saved is a change lost."""
        self.apps = {app.id: copy.copy(app) for app in apps}

    def get(self, id):
        return copy.copy(self.apps.get(id))

    def save(self, app):
        stored = self.apps.get(app.id)
        self.apps[app.id] = copy.copy(app)
        if stored:
            self.apps[app.id].disabled, self.apps[app.id].cut_off = stored.disabled, stored.cut_off
            self.apps[app.id].disables = stored.disables

    def names_and_titles(self):
        return [(id, app.definition.branding.title if app.definition.branding else None) for id, app in self.apps.items()]

    def disable(self, id):
        self.apps[id].disabled, self.apps[id].disables = True, self.apps[id].disables + 1

    def enable(self, id, disables):
        if self.apps[id].disables != disables:
            return False
        self.apps[id].disabled = False
        return True

    def set_cut_off(self, id, at):
        self.apps[id].cut_off = max(at, self.apps[id].cut_off or at)


class FakeTokenRepo:
    """`tokens` maps a digest to the name it registers and when it expires."""

    def __init__(self, tokens=None):
        self.tokens = dict(tokens or {})
        self.used = set()

    def add(self, digest, name, expires_at):
        self.tokens[digest] = (name, expires_at)

    def claim(self, digest, name, now):
        if digest in self.used or self.tokens.get(digest, ("", now))[0] != name or self.tokens[digest][1] <= now:
            return False
        self.used.add(digest)
        return True

    def release(self, digest):
        self.used.discard(digest)


class FakeIdentity:
    """`scopes` holds the names of the apps whose callback scope exists; `scope_fails` refuses to make one."""

    def __init__(self, down=False, taken=(), held=(), scope_fails=False):
        self.down, self.taken, self.held, self.scope_fails = down, set(taken), set(held), scope_fails
        self.clients = {}
        self.scopes = set()
        self.updated = []

    def create(self, definition):
        self._up()
        if definition.name in self.taken or f"uuid-{definition.name}" in self.clients:
            raise NameTaken()
        self.clients[f"uuid-{definition.name}"] = True
        return Credentials(f"uuid-{definition.name}", f"service-{definition.name}", "secret")

    def update(self, client_uuid, definition):
        self._up()
        self.updated.append((client_uuid, definition))

    def delete(self, client_uuid):
        self.clients.pop(client_uuid, None)

    def set_enabled(self, client_uuid, enabled):
        self._up()
        self.clients[client_uuid] = enabled

    def add_callback_scope(self, name):
        self._up()
        if self.scope_fails:
            raise Unavailable()
        self.scopes.add(name)

    def remove_callback_scope(self, name):
        self.scopes.discard(name)

    def renew_secret(self, client_uuid):
        self._up()
        return "new-secret"

    def held_roles(self, client_uuid, roles):
        self._up()
        return frozenset(roles) & self.held

    def _up(self):
        if self.down:
            raise Unavailable()


class FakePermissionModel:
    def __init__(self, down=False):
        self.down = down
        self.stores = set()
        self.replaced = []

    def create(self, definition):
        if self.down:
            raise Unavailable()
        self.stores.add("store")
        return "store", "model-1"

    def replace(self, store_id, definition):
        if self.down:
            raise Unavailable()
        self.replaced.append((store_id, definition))
        return "model-2"

    def delete(self, store_id):
        self.stores.discard(store_id)


class FakeUsage:
    def __init__(self, types=(), granted=()):
        self._types, self._granted = frozenset(types), frozenset(granted)

    def resource_types(self, app):
        return self._types

    def granted(self, app):
        return self._granted


class FakeTokenVerifier:
    def __init__(self, callers=None, down=False):
        self.callers, self.down = dict(callers or {}), down

    def verify(self, token) -> Caller | None:
        if self.down:
            raise Unavailable()
        return self.callers.get(token)


class FakeRateLimiter:
    """Counts per key and window; `hits` is what each had already received."""

    def __init__(self, hits=0):
        self.before, self.counts = hits, {}

    def hit(self, key, window, amount=1):
        self.counts[key, window] = self.counts.get((key, window), self.before) + amount
        return self.counts[key, window]
