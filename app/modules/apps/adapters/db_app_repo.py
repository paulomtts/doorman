from sqlmodel import col, update

from app.modules.apps.domain.app import App
from app.modules.apps.domain.published import Definition
from app.modules.apps.domain.values import AppId
from app.platform.sql import Engine, Session
from app.platform.sql.tables.apps import AppRow


class DbAppRepo:
    def __init__(self, engine: Engine):
        self._engine = engine

    def get(self, id: AppId) -> App | None:
        with Session(self._engine) as session:
            row = session.get(AppRow, id)
            return None if row is None else self._to_domain(row)

    def save(self, app: App) -> None:
        definition = app.definition
        row = AppRow(
            id=app.id,
            definition={
                "name": definition.name,
                "redirect_uris": list(definition.redirect_uris),
                "resource_types": {kind: list(actions) for kind, actions in definition.resource_types.items()},
                "roles": {role: list(permissions) for role, permissions in definition.roles.items()},
                "home_url": definition.home_url,
            },
            client_uuid=app.client_uuid,
            service_account_id=app.service_account_id,
            store_id=app.store_id,
            model_id=app.model_id,
            disabled=app.disabled,
        )
        with Session(self._engine) as session:
            stored = session.get(AppRow, app.id)
            if stored is not None:
                row.disabled = stored.disabled
            session.merge(row)
            session.commit()

    def set_disabled(self, id: AppId, disabled: bool) -> None:
        with Session(self._engine) as session:
            session.exec(update(AppRow).where(col(AppRow.id) == id).values(disabled=disabled))
            session.commit()

    def _to_domain(self, row: AppRow) -> App:
        stored = row.definition
        definition = Definition(
            name=stored["name"],
            redirect_uris=tuple(stored["redirect_uris"]),
            resource_types={kind: tuple(actions) for kind, actions in stored["resource_types"].items()},
            roles={role: tuple(permissions) for role, permissions in stored["roles"].items()},
            home_url=stored["home_url"],
        )
        return App(AppId(row.id), definition, row.client_uuid, row.service_account_id, row.store_id, row.model_id, row.disabled)
