from app.kernel.locks import Locks
from app.kernel.time import Clock
from app.modules.apps.application.ports.app_repo import AppRepo
from app.modules.apps.application.ports.identity import Identity
from app.modules.apps.domain.app import App
from app.modules.apps.domain.errors import AppMissing
from app.modules.apps.domain.values import AppId


class OperationsService:
    def __init__(self, apps: AppRepo, identity: Identity, locks: Locks, clock: Clock):
        self._apps, self._identity, self._locks, self._clock = apps, identity, locks, clock

    def set_enabled(self, id: AppId, enabled: bool) -> bool:
        """Disabling is recorded at once, before waiting for anything: this service refuses the app from then on, however
        long its own changes keep the lock and even if the identity system then fails. It is recorded again once the
        identity system has answered, so it also outlasts an enable asked for after it that got the lock first.

        Enabling a disabled app is recorded last, after a cut-off, so no token issued before it (to whoever held the
        credentials then) works again; enabling an app that is not disabled cuts nothing off, so sending it twice leaves
        live tokens working. An enable never undoes a disable asked for after it began, even one that then failed: it
        leaves the client off in the identity system too, and answers that the app is disabled."""
        began = self._load(id)
        if not enabled:
            self._apps.disable(id)
        with self._locks.hold(id):
            now = self._load(id)
            if enabled and now.disables != began.disables:
                return False
            self._identity.set_enabled(began.client_uuid, enabled)
            if not enabled:
                self._apps.disable(id)
                return False
            if now.disabled:
                self._cut_off(id)
            if self._apps.enable(id, began.disables):
                return True
            self._identity.set_enabled(began.client_uuid, False)
            return False

    def renew_secret(self, id: AppId) -> str:
        """Tokens are cut off before waiting for the lock, and again once the identity system has answered, or failed to:
        the old secret kept working until then, and a renewal that timed out may still have happened."""
        client_uuid = self._load(id).client_uuid
        self._cut_off(id)
        with self._locks.hold(id):
            try:
                return self._identity.renew_secret(client_uuid)
            finally:
                self._cut_off(id)

    def _cut_off(self, id: AppId) -> None:
        self._apps.set_cut_off(id, int(self._clock.now().timestamp()))

    def _load(self, id: AppId) -> App:
        app = self._apps.get(id)
        if app is None:
            raise AppMissing()
        return app
