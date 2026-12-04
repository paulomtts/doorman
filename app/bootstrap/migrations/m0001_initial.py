from sqlmodel import SQLModel

from app.platform.sql import Engine
from app.platform.sql.tables.apps import AppRow
from app.platform.sql.tables.rate_limits import HitRow
from app.platform.sql.tables.registration_tokens import RegistrationTokenRow
from app.platform.sql.tables.resources import GrantRow, ResourceRow


def upgrade(engine: Engine) -> None:
    tables = [row.__table__ for row in (AppRow, RegistrationTokenRow, ResourceRow, GrantRow, HitRow)]
    SQLModel.metadata.create_all(engine, tables=tables)
