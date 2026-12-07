from urllib.parse import urlsplit

from app.modules.relay.domain.address import Address
from app.platform.callbacks import Webhooks

PORTS = {"https": 443, "http": 80}


class HttpCallbacks:
    """Posts a delivery to its endpoint. Unless local callbacks are allowed, only over HTTPS and only when every address
    the name resolves to now is one on the internet; the post then goes to the address that was checked."""

    def __init__(self, webhooks: Webhooks):
        self._webhooks = webhooks

    def post(self, url: str, token: str, body: bytes) -> int | None:
        """None, with nothing sent, for an address that cannot be called: another scheme, no host, a port out of
        range, a name that does not resolve or one that resolves inward."""
        try:
            parts = urlsplit(url)
            port = PORTS.get(parts.scheme, 0) if parts.port is None else parts.port
        except ValueError:
            return None
        if parts.scheme not in PORTS or not parts.hostname or not 1 <= port <= 65535:
            return None
        if self._webhooks.allow_local:
            return self._webhooks.post(url, None, token, body)
        if parts.scheme != "https":
            return None
        addresses = self._webhooks.resolve(parts.hostname, port)
        if not addresses or not all(Address.reachable(address) for address in addresses):
            return None
        return self._webhooks.post(url, addresses[0], token, body)
