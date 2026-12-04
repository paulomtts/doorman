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
            self.apps[app.id].disabled = stored.disabled

    def set_disabled(self, id, disabled):
        self.apps[id].disabled = disabled


class FakeTokenRepo:
    def __init__(self, tokens=None):
        self.tokens = dict(tokens or {})
        self.used = set()

    def add(self, digest, expires_at):
        self.tokens[digest] = expires_at

    def claim(self, digest, now):
        if digest in self.used or digest not in self.tokens or self.tokens[digest] <= now:
            return False
        self.used.add(digest)
        return True

    def release(self, digest):
        self.used.discard(digest)


class FakeIdentity:
    def __init__(self, down=False, taken=(), held=()):
        self.down, self.taken, self.held = down, set(taken), set(held)
        self.clients = {}
        self.updated = []

    def create(self, definition):
        self._up()
        if definition.name in self.taken:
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

    def hit(self, key, window):
        self.counts[key, window] = self.counts.get((key, window), self.before) + 1
        return self.counts[key, window]
