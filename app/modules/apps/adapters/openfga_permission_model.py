from app.kernel.errors import Unavailable
from app.kernel.logic.roles import MEMBER
from app.modules.apps.domain.published import Definition
from app.platform.openfga import OpenFga

USER = {"directly_related_user_types": [{"type": "user"}]}


class OpenFgaPermissionModel:
    """Roles are relations; app-wide ones hang on `app:self`, and every item points to it through `parent`."""

    def __init__(self, fga: OpenFga):
        self._fga = fga

    def create(self, definition: Definition) -> tuple[str, str]:
        store = self._fga.request("POST", "/stores", {"name": definition.name})["id"]
        try:
            return store, self.replace(store, definition)
        except Unavailable:
            self.delete(store)
            raise

    def replace(self, store_id: str, definition: Definition) -> str:
        roles = (MEMBER, *definition.roles)
        types = [{"type": "user"}, self._type("app", roles)]
        types += [self._item(kind, actions, definition) for kind, actions in definition.resource_types.items()]
        body = {"schema_version": "1.1", "type_definitions": types}
        return self._fga.request("POST", f"/stores/{store_id}/authorization-models", body)["authorization_model_id"]

    def delete(self, store_id: str) -> None:
        self._fga.request("DELETE", f"/stores/{store_id}")

    def _type(self, name: str, roles: tuple[str, ...]) -> dict:
        return {
            "type": name,
            "relations": {f"role_{role}": {"this": {}} for role in roles},
            "metadata": {"relations": {f"role_{role}": USER for role in roles}},
        }

    def _item(self, kind: str, actions: tuple[str, ...], definition: Definition) -> dict:
        item = self._type(kind, (MEMBER, *definition.roles))
        item["relations"]["parent"] = {"this": {}}
        item["metadata"]["relations"]["parent"] = {"directly_related_user_types": [{"type": "app"}]}
        for action in actions:
            granting = [role for role, permissions in definition.roles.items() if f"{kind}:{action}" in permissions]
            if granting:
                item["relations"][f"can_{action}"] = {"union": {"child": [step for role in granting for step in self._via(role)]}}
        return item

    def _via(self, role: str) -> tuple[dict, dict]:
        relation = f"role_{role}"
        return (
            {"computedUserset": {"relation": relation}},
            {"tupleToUserset": {"tupleset": {"relation": "parent"}, "computedUserset": {"relation": relation}}},
        )
