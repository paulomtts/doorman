from sqlmodel import JSON, Column, Field, SQLModel


class AppRow(SQLModel, table=True):
    __tablename__ = "apps"
    id: str = Field(primary_key=True)
    definition: dict = Field(sa_column=Column(JSON, nullable=False))
    client_uuid: str
    service_account_id: str
    store_id: str
    model_id: str
    disabled: bool = False
