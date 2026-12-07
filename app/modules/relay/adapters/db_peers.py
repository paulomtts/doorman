from app.modules.relay.domain.peer import Peer
from app.platform.sql import Engine
from app.platform.sql.tables.apps import AppRow
from app.platform.sql.transaction import transaction


class DbPeers:
    """Apps as the `apps` table holds them now, read anew at every call."""

    def __init__(self, engine: Engine):
        self._engine = engine

    def get(self, name: str) -> Peer | None:
        with transaction(self._engine) as session:
            row = session.get(AppRow, name)
            if row is None:
                return None
            stored = row.definition
            return Peer(
                row.id,
                row.disabled,
                row.cut_off,
                {endpoint: (found["url"], found.get("pace")) for endpoint, found in stored.get("endpoints", {}).items()},
                {job: (accept["endpoint"], tuple(accept.get("from_apps", ()))) for job, accept in stored.get("accepts", {}).items()},
                {event: tuple(apps) for event, apps in stored.get("publishes", {}).items()},
            )
