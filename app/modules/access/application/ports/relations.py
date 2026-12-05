from collections.abc import Iterable, Sequence
from typing import Protocol

from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.grant import Grant
from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import UserId


class Relations(Protocol):
    """What permission checks are answered from."""

    def write(self, catalog: Catalog, grant: Grant) -> None: ...
    def delete(self, catalog: Catalog, grants: Iterable[Grant]) -> None: ...
    def allows(self, catalog: Catalog, user: UserId, held: Iterable[str], action: str, resource: Resource) -> bool:
        """`held` are the person's app-wide roles, which count on every item."""
        ...

    def allowed_among(
        self, catalog: Catalog, user: UserId, held: Iterable[str], action: str, resources: Sequence[Resource]
    ) -> frozenset[Resource]:
        """Those of `resources` on which `allows` would say yes, asked the same way; fails whole if any one cannot be
        answered."""
        ...

    def allowed_actions(
        self, catalog: Catalog, user: UserId, held: Iterable[str], actions: Sequence[str], resource: Resource
    ) -> frozenset[str]:
        """Those of `actions` on `resource` for which `allows` would say yes, asked the same way; fails whole if any one
        cannot be answered."""
        ...
