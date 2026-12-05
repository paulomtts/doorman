from app.kernel.logic.cut_off import issued_after_cut_off
from app.modules.apps.domain.errors import CallerRefused, InvalidDefinition
from app.modules.apps.domain.published import Definition
from app.modules.apps.domain.values import AppId


class App:
    def __init__(
        self,
        id: AppId,
        definition: Definition,
        client_uuid: str,
        service_account_id: str,
        store_id: str,
        model_id: str,
        disabled: bool = False,
        cut_off: int | None = None,
        disables: int = 0,
    ):
        self.id, self.definition = id, definition
        self.client_uuid, self.service_account_id = client_uuid, service_account_id
        self.store_id, self.model_id = store_id, model_id
        self.disabled, self.cut_off = disabled, cut_off
        self.disables = disables
        """How many disables have been asked for: an enable lands only if none was asked since it began."""

    def admit(self, subject: str, issued_at: int) -> None:
        """Only the app's own service account speaks for it: a signed-in person's token has the same client and audience."""
        if subject != self.service_account_id:
            raise CallerRefused()
        self.require_current(issued_at)

    def require_current(self, issued_at: int) -> None:
        """The app is enabled, and a token issued at `issued_at` (epoch seconds) is newer than its cut-off: one from the
        same second as a secret renewal or a re-enable could have been taken by whoever held the credentials before."""
        if self.disabled or not issued_after_cut_off(issued_at, self.cut_off):
            raise CallerRefused()

    def require_same_name(self, definition: Definition) -> None:
        if definition.name != self.definition.name:
            raise InvalidDefinition("An app cannot change its name.")

    def redefine(self, definition: Definition, model_id: str) -> None:
        self.require_same_name(definition)
        self.definition, self.model_id = definition, model_id
