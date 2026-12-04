from collections.abc import Iterable

from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.grant import Grant
from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import UserId
from app.platform.openfga import OpenFga

BATCH = 100


class OpenFgaRelations:
    def __init__(self, fga: OpenFga):
        self._fga = fga

    def write(self, catalog: Catalog, grant: Grant) -> None:
        self._change(catalog, "writes", {"tuple_keys": [self._tuple(grant)], "on_duplicate": "ignore"})

    def delete(self, catalog: Catalog, grants: Iterable[Grant]) -> None:
        keys = [self._tuple(grant) for grant in grants]
        for start in range(0, len(keys), BATCH):
            self._change(catalog, "deletes", {"tuple_keys": keys[start : start + BATCH], "on_missing": "ignore"})

    def allows(self, catalog: Catalog, user: UserId, held: Iterable[str], action: str, resource: Resource) -> bool:
        item = f"{resource.type}:{resource.id}"
        app_wide = [{"user": f"user:{user}", "relation": f"role_{role}", "object": "app:self"} for role in sorted(held)]
        body = {
            "authorization_model_id": catalog.model_id,
            "tuple_key": {"user": f"user:{user}", "relation": f"can_{action}", "object": item},
            "contextual_tuples": {"tuple_keys": [*app_wide, {"user": "app:self", "relation": "parent", "object": item}]},
        }
        return bool(self._fga.request("POST", f"/stores/{catalog.store_id}/check", body).get("allowed", False))

    def _change(self, catalog: Catalog, kind: str, change: dict) -> None:
        body = {"authorization_model_id": catalog.model_id, kind: change}
        self._fga.request("POST", f"/stores/{catalog.store_id}/write", body)

    def _tuple(self, grant: Grant) -> dict:
        resource = grant.resource
        return {"user": f"user:{grant.user}", "relation": f"role_{grant.role}", "object": f"{resource.type}:{resource.id}"}
