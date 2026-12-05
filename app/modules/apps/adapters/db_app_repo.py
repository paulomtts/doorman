from dataclasses import asdict

from sqlmodel import col, or_, select, update

from app.modules.apps.domain.app import App
from app.modules.apps.domain.published import Accept, Branding, Definition, Endpoint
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
                "branding": asdict(definition.branding) if definition.branding else None,
                "endpoints": {name: asdict(endpoint) for name, endpoint in definition.endpoints.items()},
                "accepts": {job: asdict(accept) for job, accept in definition.accepts.items()},
                "publishes": {event: list(apps) for event, apps in definition.publishes.items()},
            },
            client_uuid=app.client_uuid,
            service_account_id=app.service_account_id,
            store_id=app.store_id,
            model_id=app.model_id,
            disabled=app.disabled,
            cut_off=app.cut_off,
        )
        with Session(self._engine) as session:
            stored = session.get(AppRow, app.id)
            if stored is not None:
                row.disabled, row.cut_off, row.disables = stored.disabled, stored.cut_off, stored.disables
            session.merge(row)
            session.commit()

    def names_and_titles(self) -> list[tuple[AppId, str | None]]:
        with Session(self._engine) as session:
            rows = session.exec(select(AppRow.id, AppRow.definition)).all()
        return [(AppId(id), (stored.get("branding") or {}).get("title")) for id, stored in rows]

    def disable(self, id: AppId) -> None:
        self._change(id, disabled=True, disables=col(AppRow.disables) + 1)

    def enable(self, id: AppId, disables: int) -> bool:
        return self._change(id, col(AppRow.disables) == disables, disabled=False) > 0

    def set_cut_off(self, id: AppId, at: int) -> None:
        self._change(id, or_(col(AppRow.cut_off).is_(None), col(AppRow.cut_off) < at), cut_off=at)

    def _change(self, id: AppId, *conditions: object, **values: object) -> int:
        with Session(self._engine) as session:
            changed = session.exec(update(AppRow).where(col(AppRow.id) == id, *conditions).values(**values)).rowcount
            session.commit()
        return changed

    def _to_domain(self, row: AppRow) -> App:
        stored = row.definition
        definition = Definition(
            name=stored["name"],
            redirect_uris=tuple(stored["redirect_uris"]),
            resource_types={kind: tuple(actions) for kind, actions in stored["resource_types"].items()},
            roles={role: tuple(permissions) for role, permissions in stored["roles"].items()},
            home_url=stored["home_url"],
            branding=Branding(**stored["branding"]) if stored.get("branding") else None,
            endpoints={name: Endpoint(**endpoint) for name, endpoint in stored.get("endpoints", {}).items()},
            accepts={job: Accept(accept["endpoint"], tuple(accept["from_apps"])) for job, accept in stored.get("accepts", {}).items()},
            publishes={event: tuple(apps) for event, apps in stored.get("publishes", {}).items()},
        )
        return App(
            AppId(row.id),
            definition,
            row.client_uuid,
            row.service_account_id,
            row.store_id,
            row.model_id,
            row.disabled,
            row.cut_off,
            row.disables,
        )
