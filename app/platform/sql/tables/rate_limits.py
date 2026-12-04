from sqlmodel import Field, SQLModel


class HitRow(SQLModel, table=True):
    __tablename__ = "rate_limit_hits"
    key: str = Field(primary_key=True)
    window: int = Field(primary_key=True)
    count: int = 1
