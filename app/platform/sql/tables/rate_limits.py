from sqlmodel import BigInteger, Field, SQLModel


class HitRow(SQLModel, table=True):
    __tablename__ = "rate_limit_hits"
    key: str = Field(primary_key=True)
    window: int = Field(primary_key=True, sa_type=BigInteger, index=True)
    """The window's start, in epoch seconds."""
    count: int = 1
