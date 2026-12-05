from app.modules.access.domain.catalog import Catalog
from app.platform.sql import Engine, Session
from app.platform.sql.tables.apps import AppRow


class DbCatalogs:
    def __init__(self, engine: Engine):
        self._engine = engine

    def get(self, app: str) -> Catalog | None:
        with Session(self._engine) as session:
            row = session.get(AppRow, app)
            if row is None:
                return None
            declared = row.definition
            return Catalog(
                row.id,
                row.client_uuid,
                row.store_id,
                row.model_id,
                declared["home_url"],
                {kind: tuple(actions) for kind, actions in declared["resource_types"].items()},
                {role: tuple(permissions) for role, permissions in declared["roles"].items()},
                row.disabled,
                row.cut_off,
            )
