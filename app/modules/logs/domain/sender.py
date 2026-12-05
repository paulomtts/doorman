from app.kernel.logic.cut_off import issued_after_cut_off
from app.modules.logs.domain.errors import SenderRefused


class Sender:
    """An app as the log intake sees it at the moment its lines would be stored."""

    def __init__(self, disabled: bool, cut_off: int | None):
        self.disabled, self.cut_off = disabled, cut_off

    def require_current(self, issued_at: int) -> None:
        """Lines are stored only while the app is enabled and the token they came with is newer than its cut-off."""
        if self.disabled or not issued_after_cut_off(issued_at, self.cut_off):
            raise SenderRefused()
