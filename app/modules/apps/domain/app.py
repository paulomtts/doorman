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
    ):
        self.id, self.definition = id, definition
        self.client_uuid, self.service_account_id = client_uuid, service_account_id
        self.store_id, self.model_id = store_id, model_id
        self.disabled = disabled

    def admit(self, subject: str) -> None:
        """Only the app's own service account speaks for it: a signed-in person's token has the same client and audience."""
        if self.disabled or subject != self.service_account_id:
            raise CallerRefused()

    def require_same_name(self, definition: Definition) -> None:
        if definition.name != self.definition.name:
            raise InvalidDefinition("An app cannot change its name.")

    def redefine(self, definition: Definition, model_id: str) -> None:
        self.require_same_name(definition)
        self.definition, self.model_id = definition, model_id
