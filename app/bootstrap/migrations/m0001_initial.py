from sqlmodel import SQLModel

from app.platform.sql import Engine
from app.platform.sql.tables.apps import AppRow
from app.platform.sql.tables.credits import BalanceRow, CreditKeyRow
from app.platform.sql.tables.rate_limits import HitRow
from app.platform.sql.tables.registration_tokens import RegistrationTokenRow
from app.platform.sql.tables.relay import DeliveryRow, LineRow, PublicationRow, SubscriptionRow
from app.platform.sql.tables.resources import GrantRow, ResourceRow

TABLES = tuple(
    row.__table__
    for row in (
        AppRow,
        RegistrationTokenRow,
        ResourceRow,
        GrantRow,
        HitRow,
        BalanceRow,
        CreditKeyRow,
        DeliveryRow,
        PublicationRow,
        SubscriptionRow,
        LineRow,
    )
)


def upgrade(engine: Engine) -> None:
    """Creates the tables that are missing and changes none that exist. Until the project is in production this is the
    whole schema: Alembic is set up with no revisions, and the first is generated then."""
    SQLModel.metadata.create_all(engine, tables=list(TABLES))
