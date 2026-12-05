from collections.abc import Iterable, Sequence

from app.kernel.errors import Unavailable
from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.grant import Grant
from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import UserId
from app.platform.openfga import OpenFga

BATCH = 100
CHECKS_PER_BATCH = 50
"""OpenFGA's default for the checks one batch check may hold (`OPENFGA_MAX_CHECKS_PER_BATCH_CHECK`)."""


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
        body = {"authorization_model_id": catalog.model_id, **self._question(user, sorted(held), action, resource)}
        return bool(self._fga.request("POST", f"/stores/{catalog.store_id}/check", body).get("allowed", False))

    def allowed_among(
        self, catalog: Catalog, user: UserId, held: Iterable[str], action: str, resources: Sequence[Resource]
    ) -> frozenset[Resource]:
        """Each item is asked exactly as `allows` asks it, in batches of the most the store takes in one call. An item the
        store leaves unanswered, or answers with an error, fails the whole call: it is never read as a no, nor a yes."""
        roles, allowed = sorted(held), set()
        for start in range(0, len(resources), CHECKS_PER_BATCH):
            batch = resources[start : start + CHECKS_PER_BATCH]
            checks = [{**self._question(user, roles, action, item), "correlation_id": str(n)} for n, item in enumerate(batch)]
            body = {"authorization_model_id": catalog.model_id, "checks": checks}
            answers = self._fga.request("POST", f"/stores/{catalog.store_id}/batch-check", body).get("result") or {}
            for number, item in enumerate(batch):
                answer = answers.get(str(number))
                if not isinstance(answer, dict) or answer.get("error"):
                    raise Unavailable("The permission store left an item unanswered.")
                if answer.get("allowed") is True:
                    allowed.add(item)
        return frozenset(allowed)

    def allowed_actions(
        self, catalog: Catalog, user: UserId, held: Iterable[str], actions: Sequence[str], resource: Resource
    ) -> frozenset[str]:
        """Each action is asked exactly as `allows` asks it, in batches of the most the store takes in one call. An
        action the store leaves unanswered, or answers with an error, fails the whole call."""
        roles, allowed = sorted(held), set()
        for start in range(0, len(actions), CHECKS_PER_BATCH):
            batch = actions[start : start + CHECKS_PER_BATCH]
            checks = [{**self._question(user, roles, action, resource), "correlation_id": str(n)} for n, action in enumerate(batch)]
            body = {"authorization_model_id": catalog.model_id, "checks": checks}
            answers = self._fga.request("POST", f"/stores/{catalog.store_id}/batch-check", body).get("result") or {}
            for number, action in enumerate(batch):
                answer = answers.get(str(number))
                if not isinstance(answer, dict) or answer.get("error"):
                    raise Unavailable("The permission store left an action unanswered.")
                if answer.get("allowed") is True:
                    allowed.add(action)
        return frozenset(allowed)

    def _question(self, user: UserId, held: list[str], action: str, resource: Resource) -> dict:
        item = f"{resource.type}:{resource.id}"
        app_wide = [{"user": f"user:{user}", "relation": f"role_{role}", "object": "app:self"} for role in held]
        return {
            "tuple_key": {"user": f"user:{user}", "relation": f"can_{action}", "object": item},
            "contextual_tuples": {"tuple_keys": [*app_wide, {"user": "app:self", "relation": "parent", "object": item}]},
        }

    def _change(self, catalog: Catalog, kind: str, change: dict) -> None:
        body = {"authorization_model_id": catalog.model_id, kind: change}
        self._fga.request("POST", f"/stores/{catalog.store_id}/write", body)

    def _tuple(self, grant: Grant) -> dict:
        resource = grant.resource
        return {"user": f"user:{grant.user}", "relation": f"role_{grant.role}", "object": f"{resource.type}:{resource.id}"}
