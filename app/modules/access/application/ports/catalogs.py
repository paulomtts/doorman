from typing import Protocol

from app.modules.access.domain.catalog import Catalog


class Catalogs(Protocol):
    def get(self, app: str) -> Catalog | None: ...
