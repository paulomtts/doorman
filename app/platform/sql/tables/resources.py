from sqlmodel import Field, SQLModel


class ResourceRow(SQLModel, table=True):
    __tablename__ = "resources"
    app_id: str = Field(primary_key=True)
    type: str = Field(primary_key=True)
    resource_id: str = Field(primary_key=True)


class GrantRow(SQLModel, table=True):
    __tablename__ = "grants"
    app_id: str = Field(primary_key=True)
    type: str = Field(primary_key=True)
    resource_id: str = Field(primary_key=True)
    user_id: str = Field(primary_key=True, index=True)
    role: str = Field(primary_key=True)
