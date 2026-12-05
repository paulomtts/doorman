from app.modules.logs.domain.sender import Sender
from app.platform.sql import Engine, Session
from app.platform.sql.tables.apps import AppRow


class DbSenders:
    def __init__(self, engine: Engine):
        self._engine = engine

    def get(self, app: str) -> Sender | None:
        with Session(self._engine) as session:
            row = session.get(AppRow, app)
            return None if row is None else Sender(row.disabled, row.cut_off)
