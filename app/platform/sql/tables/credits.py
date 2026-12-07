from sqlalchemy import String
from sqlmodel import JSON, BigInteger, Column, Field, SQLModel

BYTES = String().with_variant(String(collation="C"), "postgresql")
"""Text ordered by its bytes, as Python orders it (code points, which UTF-8 bytes keep), so rows locked in the
database's order and names sorted in Python are taken in the same order. SQLite orders text by its bytes already."""


class BalanceRow(SQLModel, table=True):
    """One of an app's balances as last written: `amount` as of the refill clock `at`, in epoch microseconds. Its rows
    are locked by app and then by name, and the names are ordered as bytes."""

    __tablename__ = "balances"
    app: str = Field(primary_key=True, sa_type=BYTES)
    name: str = Field(primary_key=True, sa_type=BYTES)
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
