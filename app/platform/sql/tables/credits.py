from sqlmodel import JSON, BigInteger, Column, Field, SQLModel


class BalanceRow(SQLModel, table=True):
    """One of an app's balances as last written: `amount` as of the refill clock `at`, in epoch microseconds."""

    __tablename__ = "balances"
    app: str = Field(primary_key=True)
    name: str = Field(primary_key=True)
    amount: int = Field(sa_type=BigInteger)
    capacity: int = Field(sa_type=BigInteger)
    mode: str
    refill_amount: int = Field(sa_type=BigInteger)
    refill_per: int = Field(sa_type=BigInteger)
    at: int = Field(sa_type=BigInteger)


class CreditKeyRow(SQLModel, table=True):
    """The answer a move gave under an app's key, kept for a day."""

    __tablename__ = "credit_keys"
    app: str = Field(primary_key=True)
    key: str = Field(primary_key=True)
    answer: dict = Field(sa_column=Column(JSON, nullable=False))
    at: int = Field(sa_type=BigInteger, index=True)
    """When it was written, in epoch seconds."""
