from datetime import datetime

from sqlmodel import DateTime, Field, SQLModel


class RegistrationTokenRow(SQLModel, table=True):
    __tablename__ = "registration_tokens"
    digest: str = Field(primary_key=True)
    name: str
    expires_at: datetime = Field(sa_type=DateTime(timezone=True))
    used: bool = False
