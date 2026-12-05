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
NAMES_AND_TITLES = "names and titles"
"""The one lock shared by every registration and every update that sets a title. It covers only reading every app's
name and title, comparing, and saving the app: no Keycloak or OpenFGA call is made under it, so a slow one holds up no
other app. An app name holds no space, so no app's own lock is this one."""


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
        allow_local_callbacks: bool,
        locks: Locks,
    ):
        self._apps, self._tokens, self._identity = apps, tokens, identity
        self._models, self._usage, self._clock = models, usage, clock
        self._allow_local, self._allow_local_callbacks, self._locks = allow_local, allow_local_callbacks, locks

    def issue_token(self, name: str) -> tuple[str, datetime]:
        """A token registers one name, chosen by the operator: whoever gets hold of it cannot take another. None is issued
        for a name already registered, or that another app holds as its title, which it could never register; the
        answer names that app, which must change its title first. Registering still finds a name taken, or held as a
        title, after its token was issued."""
        Definition.check_name(name)
        if self._apps.get(AppId(name)) is not None:
            raise NameTaken()
        holder = Definition.title_holder(name, self._apps.names_and_titles())
        if holder is not None:
            raise NameTaken(f"The name '{name}' is the title of the app '{holder}': that app must change its title first.")
        token = secrets.token_urlsafe(32)
        expires_at = self._clock.now() + TOKEN_LIFETIME
        self._tokens.add(self._digest(token), name, expires_at)
        return token, expires_at

    def register(self, token: str, definition: Definition) -> tuple[AppId, str]:
        """Claims the token before comparing the name and title with other apps', so only a token's holder learns which
        are taken, and it registers one app at most. A refusal or a failure after the claim undoes what was made and frees
        the token; a token for another name is refused and stays unused. The comparison is made before anything is made,
        and again under the shared lock as the app is saved."""
        definition.check(self._allow_local, self._allow_local_callbacks)
        digest = self._digest(token)
        if not self._tokens.claim(digest, definition.name, self._clock.now()):
            raise TokenRejected()
        try:
            self._require_own_name_and_title(definition)
            return self._create(definition)
        except Exception:
            self._tokens.release(digest)
            raise

    def definition(self, id: AppId, issued_at: int) -> Definition:
        """What the app last registered or updated successfully: a failed update saves nothing. Read only, so it takes no
        lock; like a change, it is refused to a disabled app and to a token from before the app's cut-off."""
        app = self._apps.get(id)
        if app is None:
            raise AppMissing()
        app.require_current(issued_at)
        return app.definition

    def update(self, id: AppId, definition: Definition, issued_at: int) -> None:
        definition.check(self._allow_local, self._allow_local_callbacks)
        with self._locks.hold(id):
            self._apply(id, definition, issued_at)

    def _apply(self, id: AppId, definition: Definition, issued_at: int) -> None:
        """Read while holding the lock, so an update that waited for it does not land after a disable, a renewal or a
        re-enable has returned: the caller's token must still be newer than the app's cut-off. A title is compared
        before anything changes, and again under the shared lock as the definition is saved; if it is refused then, or
        the save fails, Keycloak is given back the old definition."""
        app = self._apps.get(id)
        if app is None:
            raise AppMissing()
        app.require_current(issued_at)
        app.require_same_name(definition)
        definition.require_own_title(self._apps.names_and_titles())
        held = self._identity.held_roles(app.client_uuid, removed_roles(app.definition, definition))
        reasons = still_in_use(definition, self._usage.resource_types(id), self._usage.granted(id), held)
        if reasons:
            raise StillInUse("Still in use: " + "; ".join(reasons) + ".")
        before = app.definition
        app.redefine(definition, self._models.replace(app.store_id, definition))
        self._identity.update(app.client_uuid, definition)
        try:
            self._save_titled(app)
        except Exception:
            self._identity.update(app.client_uuid, before)
            raise

    def _save_titled(self, app: App) -> None:
        """An app without a title can clash with nobody, so it is saved without the shared lock."""
        if app.definition.title is None:
            self._apps.save(app)
            return
        with self._locks.hold(NAMES_AND_TITLES):
            app.definition.require_own_title(self._apps.names_and_titles())
            self._apps.save(app)

    def _create(self, definition: Definition) -> tuple[AppId, str]:
        id = AppId(definition.name)
        if self._apps.get(id) is not None:
            raise NameTaken()
        credentials = self._identity.create(definition)
        store_id = None
        try:
            self._identity.add_callback_scope(definition.name)
            store_id, model_id = self._models.create(definition)
            app = App(id, definition, credentials.client_uuid, credentials.service_account_id, store_id, model_id)
            with self._locks.hold(NAMES_AND_TITLES):
                self._require_own_name_and_title(definition)
                self._apps.save(app)
        except Exception:
            self._undo(definition.name, credentials.client_uuid, store_id)
            raise
        return id, credentials.secret

    def _require_own_name_and_title(self, definition: Definition) -> None:
        apps = self._apps.names_and_titles()
        definition.require_own_title(apps)
        definition.require_own_name(apps)

    def _undo(self, name: str, client_uuid: str, store_id: str | None) -> None:
        """The client goes even if the callback scope or the store cannot, so the name is free to register again; a
        callback scope left behind is made again by the next registration of the name."""
        try:
            self._identity.remove_callback_scope(name)
        finally:
            try:
                if store_id:
                    self._models.delete(store_id)
            finally:
                self._identity.delete(client_uuid)

    def _digest(self, token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()
