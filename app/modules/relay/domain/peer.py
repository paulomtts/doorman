from collections.abc import Mapping

from app.kernel.logic.cut_off import issued_after_cut_off
from app.modules.relay.domain.errors import SenderRefused


class Peer:
    """An app as the relay sees it: whether it may send now, and the consent its definition gives others."""

    def __init__(
        self,
        name: str,
        disabled: bool,
        cut_off: int | None,
        endpoints: Mapping[str, tuple[str, str | None]],
        accepts: Mapping[str, tuple[str, tuple[str, ...]]],
        publishes: Mapping[str, tuple[str, ...]],
    ):
        """`endpoints` maps a name to its URL and pace; `accepts` a job's name to its endpoint and the other apps it
        takes it from; `publishes` an event to the apps that may hear it."""
        self.name, self.disabled, self.cut_off = name, disabled, cut_off
        self.endpoints, self.accepts, self.publishes = endpoints, accepts, publishes

    def require_current(self, issued_at: int) -> None:
        """An app sends only while it is enabled, on a token issued after its last cut-off."""
        if self.disabled or not issued_after_cut_off(issued_at, self.cut_off):
            raise SenderRefused()

    def takes(self, job: str, sender: str) -> str | None:
        """The endpoint a job of this name from `sender` goes to, or None when it is not taken: an app always takes its
        own declared jobs, and another app's only when listed. A job whose endpoint is not declared is not taken."""
        accept = self.accepts.get(job)
        if accept is None or accept[0] not in self.endpoints:
            return None
        endpoint, senders = accept
        return endpoint if sender == self.name or sender in senders else None

    def lets_hear(self, event: str, subscriber: str) -> bool:
        """Whether `subscriber` is listed for an event this app publishes."""
        return subscriber in self.publishes.get(event, ())

    def paced_jobs(self, balance: str) -> tuple[str, ...]:
        """The names of the jobs this app takes at a declared endpoint that `balance` paces."""
        return tuple(job for job, (endpoint, _) in self.accepts.items() if self.paced_by(endpoint) == balance)

    def paced_by(self, endpoint: str) -> str | None:
        """The balance that paces the endpoint; None when none does or it is not declared."""
        address = self.endpoints.get(endpoint)
        return None if address is None else address[1]

    def address(self, endpoint: str) -> tuple[str, str | None] | None:
        """The endpoint's URL and the balance that paces it, or None when it is not declared."""
        return self.endpoints.get(endpoint)
