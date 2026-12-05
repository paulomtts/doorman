from sqlmodel import Field, Index, SQLModel


class ResourceRow(SQLModel, table=True):
    __tablename__ = "resources"
    app_id: str = Field(primary_key=True)
    type: str = Field(primary_key=True)
    resource_id: str = Field(primary_key=True)


class GrantRow(SQLModel, table=True):
    """`ix_grants_holder` finds one person's grants on one type of one app in order of item, for the list of the items
    a person may act on."""

    __tablename__ = "grants"
    __table_args__ = (Index("ix_grants_holder", "app_id", "user_id", "type", "resource_id"),)
    app_id: str = Field(primary_key=True)
    type: str = Field(primary_key=True)
    resource_id: str = Field(primary_key=True)
    user_id: str = Field(primary_key=True, index=True)
    role: str = Field(primary_key=True)
