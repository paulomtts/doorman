from app.kernel.locks import Locks
from app.modules.apps.application.ports.app_repo import AppRepo
from app.modules.apps.application.ports.identity import Identity
from app.modules.apps.domain.app import App
from app.modules.apps.domain.errors import AppMissing
from app.modules.apps.domain.values import AppId


class OperationsService:
    def __init__(self, apps: AppRepo, identity: Identity, locks: Locks):
        self._apps, self._identity, self._locks = apps, identity, locks

    def set_enabled(self, id: AppId, enabled: bool) -> bool:
        """Disabling is recorded at once, before waiting for anything: this service refuses the app from then on, however
        long its own changes keep the lock and even if the identity system then fails. Enabling is recorded last."""
        client_uuid = self._load(id).client_uuid
        if not enabled:
            self._apps.set_disabled(id, True)
        with self._locks.hold(id):
            self._identity.set_enabled(client_uuid, enabled)
            self._apps.set_disabled(id, not enabled)
        return enabled

    def renew_secret(self, id: AppId) -> str:
        with self._locks.hold(id):
            return self._identity.renew_secret(self._load(id).client_uuid)

    def _load(self, id: AppId) -> App:
        app = self._apps.get(id)
        if app is None:
            raise AppMissing()
        return app
