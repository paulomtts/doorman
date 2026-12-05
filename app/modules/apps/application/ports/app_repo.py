from typing import Protocol

from app.modules.apps.domain.app import App
from app.modules.apps.domain.values import AppId


class AppRepo(Protocol):
    def get(self, id: AppId) -> App | None: ...
    def save(self, app: App) -> None:
        """Keeps everything but whether the app is disabled, its count of disables and its cut-off, which once the app
        exists only `disable`, `enable` and `set_cut_off` change."""
        ...

    def names_and_titles(self) -> list[tuple[AppId, str | None]]:
        """Every app's name, with its branding's title or None."""
        ...

    def disable(self, id: AppId) -> None:
        """Marks the app disabled and counts one more disable, in one statement."""
        ...

    def enable(self, id: AppId, disables: int) -> bool:
        """Marks the app enabled only if its count of disables is still `disables`, read when the enable began, in one
        statement: a disable asked for since then wins. Says whether the app was marked enabled."""
        ...

    def set_cut_off(self, id: AppId, at: int) -> None:
        """Tokens issued at or before `at` (epoch seconds) no longer admit the app. A cut-off never moves back: an
        earlier `at` than the one in force changes nothing."""
        ...
