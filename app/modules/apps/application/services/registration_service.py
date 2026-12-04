import hashlib
import secrets
from datetime import datetime, timedelta

from app.kernel.locks import Locks
from app.kernel.time import Clock
from app.modules.apps.application.logic.removals import removed_roles, still_in_use
from app.modules.apps.application.ports.app_repo import AppRepo
from app.modules.apps.application.ports.identity import Identity
from app.modules.apps.application.ports.permission_model import PermissionModel
from app.modules.apps.application.ports.token_repo import TokenRepo
from app.modules.apps.application.ports.usage import Usage
from app.modules.apps.domain.app import App
from app.modules.apps.domain.errors import AppMissing, NameTaken, StillInUse, TokenRejected
from app.modules.apps.domain.published import Definition
from app.modules.apps.domain.values import AppId

TOKEN_LIFETIME = timedelta(hours=24)


class RegistrationService:
    def __init__(
        self,
        apps: AppRepo,
        tokens: TokenRepo,
        identity: Identity,
        models: PermissionModel,
        usage: Usage,
        clock: Clock,
        allow_local: bool,
        locks: Locks,
    ):
        self._apps, self._tokens, self._identity = apps, tokens, identity
        self._models, self._usage, self._clock = models, usage, clock
        self._allow_local, self._locks = allow_local, locks

    def issue_token(self) -> tuple[str, datetime]:
        token = secrets.token_urlsafe(32)
        expires_at = self._clock.now() + TOKEN_LIFETIME
        self._tokens.add(self._digest(token), expires_at)
        return token, expires_at

    def register(self, token: str, definition: Definition) -> tuple[AppId, str]:
        """Claims the token first, so it registers one app at most; a failure undoes what was made and frees the token."""
        definition.check(self._allow_local)
        digest = self._digest(token)
        if not self._tokens.claim(digest, self._clock.now()):
            raise TokenRejected()
        try:
            return self._create(definition)
        except Exception:
            self._tokens.release(digest)
            raise

    def update(self, id: AppId, definition: Definition) -> None:
        definition.check(self._allow_local)
        with self._locks.hold(id):
            self._apply(id, definition)

    def _apply(self, id: AppId, definition: Definition) -> None:
        app = self._apps.get(id)
        if app is None:
            raise AppMissing()
        app.require_same_name(definition)
        held = self._identity.held_roles(app.client_uuid, removed_roles(app.definition, definition))
        reasons = still_in_use(definition, self._usage.resource_types(id), self._usage.granted(id), held)
        if reasons:
            raise StillInUse("Still in use: " + "; ".join(reasons) + ".")
        app.redefine(definition, self._models.replace(app.store_id, definition))
        self._identity.update(app.client_uuid, definition)
        self._apps.save(app)

    def _create(self, definition: Definition) -> tuple[AppId, str]:
        id = AppId(definition.name)
        if self._apps.get(id) is not None:
            raise NameTaken()
        credentials = self._identity.create(definition)
        store_id = None
        try:
            store_id, model_id = self._models.create(definition)
            self._apps.save(App(id, definition, credentials.client_uuid, credentials.service_account_id, store_id, model_id))
        except Exception:
            self._undo(credentials.client_uuid, store_id)
            raise
        return id, credentials.secret

    def _undo(self, client_uuid: str, store_id: str | None) -> None:
        """The client goes even if the store cannot, so the name is free to register again."""
        try:
            if store_id:
                self._models.delete(store_id)
        finally:
            self._identity.delete(client_uuid)

    def _digest(self, token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()
