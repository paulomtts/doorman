from datetime import UTC, datetime

from sqlmodel import col, update

from app.platform.sql import Engine, Session
from app.platform.sql.tables.registration_tokens import RegistrationTokenRow


class DbTokenRepo:
    """Times are stored in UTC, so SQLite, which drops the zone, orders them the same way Postgres does."""

    def __init__(self, engine: Engine):
        self._engine = engine

    def add(self, digest: str, name: str, expires_at: datetime) -> None:
        with Session(self._engine) as session:
            session.add(RegistrationTokenRow(digest=digest, name=name, expires_at=expires_at.astimezone(UTC)))
            session.commit()

    def claim(self, digest: str, name: str, now: datetime) -> bool:
        statement = (
            update(RegistrationTokenRow)
            .where(
                col(RegistrationTokenRow.digest) == digest,
                col(RegistrationTokenRow.name) == name,
                col(RegistrationTokenRow.used).is_(False),
                col(RegistrationTokenRow.expires_at) > now.astimezone(UTC),
            )
            .values(used=True)
        )
        with Session(self._engine) as session:
            claimed = session.exec(statement).rowcount == 1
            session.commit()
        return claimed

    def release(self, digest: str) -> None:
        statement = update(RegistrationTokenRow).where(col(RegistrationTokenRow.digest) == digest).values(used=False)
        with Session(self._engine) as session:
            session.exec(statement)
            session.commit()
