from sqlmodel import select

from app.modules.apps.domain.values import AppId
from app.platform.sql import Engine, Session
from app.platform.sql.tables.resources import GrantRow, ResourceRow


class DbUsage:
    def __init__(self, engine: Engine):
        self._engine = engine

    def resource_types(self, app: AppId) -> frozenset[str]:
        with Session(self._engine) as session:
            return frozenset(session.exec(select(ResourceRow.type).where(ResourceRow.app_id == app).distinct()))

    def granted(self, app: AppId) -> frozenset[tuple[str, str]]:
        with Session(self._engine) as session:
            rows = session.exec(select(GrantRow.type, GrantRow.role).where(GrantRow.app_id == app).distinct())
            return frozenset((kind, role) for kind, role in rows)
