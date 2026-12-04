from typing import Protocol

from app.modules.apps.domain.app import App
from app.modules.apps.domain.values import AppId


class AppRepo(Protocol):
    def get(self, id: AppId) -> App | None: ...
    def save(self, app: App) -> None:
        """Keeps everything but whether the app is disabled, which only `set_disabled` changes once the app exists."""
        ...

    def set_disabled(self, id: AppId, disabled: bool) -> None: ...
