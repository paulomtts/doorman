from collections.abc import Iterable

from sqlmodel import col, delete, select

from app.modules.access.domain.grant import Grant
from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import UserId
from app.platform.sql import Engine, Session
from app.platform.sql.tables.resources import GrantRow, ResourceRow


class DbRecords:
    def __init__(self, engine: Engine):
        self._engine = engine

    def add_resource(self, app: str, resource: Resource) -> None:
        self._put(ResourceRow(app_id=app, type=resource.type, resource_id=resource.id))

    def has_resource(self, app: str, resource: Resource) -> bool:
        with Session(self._engine) as session:
            return session.get(ResourceRow, (app, resource.type, resource.id)) is not None

    def remove_resource(self, app: str, resource: Resource) -> None:
        self._drop(ResourceRow, (app, resource.type, resource.id))

    def remove_resources(self, app: str, resources: Iterable[Resource]) -> None:
        """One transaction: the items and the records of their grants go together, or stay together."""
        with Session(self._engine) as session:
            for resource in resources:
                at = (GrantRow.app_id == app, GrantRow.type == resource.type, GrantRow.resource_id == resource.id)
                session.exec(delete(GrantRow).where(*at))
                kept = (ResourceRow.app_id == app, ResourceRow.type == resource.type, ResourceRow.resource_id == resource.id)
                session.exec(delete(ResourceRow).where(*kept))
            session.commit()

    def add_grant(self, app: str, grant: Grant) -> None:
        resource = grant.resource
        self._put(GrantRow(app_id=app, type=resource.type, resource_id=resource.id, user_id=grant.user, role=grant.role))

    def remove_grant(self, app: str, grant: Grant) -> None:
        self._drop(GrantRow, (app, grant.resource.type, grant.resource.id, grant.user, grant.role))

    def grants_on(self, app: str, resource: Resource) -> tuple[Grant, ...]:
        return self._grants(GrantRow.app_id == app, GrantRow.type == resource.type, GrantRow.resource_id == resource.id)

    def grants_of(self, app: str, user: UserId) -> tuple[Grant, ...]:
        return self._grants(GrantRow.app_id == app, GrantRow.user_id == user)

    def every_grant(self, app: str) -> tuple[Grant, ...]:
        return self._grants(GrantRow.app_id == app)

    def items(self, app: str, kind: str, after: str | None, limit: int) -> tuple[str, ...]:
        """Read along the primary key, in the database's own order of IDs, so a page costs its own length."""
        statement = select(ResourceRow.resource_id).where(ResourceRow.app_id == app, ResourceRow.type == kind)
        if after is not None:
            statement = statement.where(col(ResourceRow.resource_id) > after)
        return self._ids(statement.order_by(col(ResourceRow.resource_id)).limit(limit))

    def granted_items(self, app: str, kind: str, user: UserId, roles: Iterable[str], after: str | None, limit: int) -> tuple[str, ...]:
        """Read along the index of each person's grants, joined to the registered items, in the same order as `items`."""
        roles = sorted(roles)
        if not roles:
            return ()
        registered = (
            (ResourceRow.app_id == GrantRow.app_id)
            & (ResourceRow.type == GrantRow.type)
            & (ResourceRow.resource_id == GrantRow.resource_id)
        )
        statement = (
            select(GrantRow.resource_id)
            .distinct()
            .join(ResourceRow, registered)
            .where(GrantRow.app_id == app, GrantRow.user_id == user, GrantRow.type == kind, col(GrantRow.role).in_(roles))
        )
        if after is not None:
            statement = statement.where(col(GrantRow.resource_id) > after)
        return self._ids(statement.order_by(col(GrantRow.resource_id)).limit(limit))

    def _ids(self, statement: object) -> tuple[str, ...]:
        with Session(self._engine) as session:
            return tuple(session.exec(statement).all())

    def _put(self, row: ResourceRow | GrantRow) -> None:
        with Session(self._engine) as session:
            session.merge(row)
            session.commit()

    def _drop(self, table: type[ResourceRow] | type[GrantRow], key: tuple[str, ...]) -> None:
        with Session(self._engine) as session:
            row = session.get(table, key)
            if row is not None:
                session.delete(row)
                session.commit()

    def _grants(self, *conditions: object) -> tuple[Grant, ...]:
        with Session(self._engine) as session:
            rows = session.exec(select(GrantRow).where(*conditions)).all()
            return tuple(Grant(Resource(row.type, row.resource_id), UserId(row.user_id), row.role) for row in rows)
