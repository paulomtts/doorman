from sqlmodel import JSON, BigInteger, Column, Field, SQLModel


class AppRow(SQLModel, table=True):
    __tablename__ = "apps"
    id: str = Field(primary_key=True)
    definition: dict = Field(sa_column=Column(JSON, nullable=False))
    client_uuid: str
    service_account_id: str
    store_id: str
    model_id: str
    disabled: bool = False
    cut_off: int | None = Field(default=None, sa_type=BigInteger)
    disables: int = Field(default=0, sa_type=BigInteger)
