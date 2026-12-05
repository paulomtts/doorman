"""What doorman delivers to an app: a job sent to it or an event it subscribed to, checked as it arrives."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field

from doorman_client.errors import Unauthenticated
from doorman_client.keys import Keys

TEXT_FIELDS = ("id", "kind", "sender", "name")
REFUSED = "This is not a delivery from doorman."


@dataclass(frozen=True)
class Delivery:
    """One delivery, as doorman sent it.

    Attributes:
        id: The delivery's ID. A delivery may arrive more than once, always with the same ID: an app that must not act
            twice compares it.
        kind: `job` or `event`.
        sender: The app that sent the job or published the event.
        name: The job's name, or the event's.
        payload: The JSON value the sender sent. Never shown by `repr`.
        attempt: Which attempt this is, from 1.
    """

    id: str
    kind: str
    sender: str
    name: str
    payload: object = field(repr=False)
    attempt: int


class Deliveries:
    """Deliveries to this app, as `doorman.deliveries`."""

    def __init__(self, keys: Keys):
        self._keys = keys

    async def verify(self, headers: Mapping[str, str], body: bytes | str) -> Delivery:
        """The delivery in a request doorman made to one of the app's endpoints, given the request's headers and its
        raw body, as any web framework gives them.

        Example:
            ```python
            @app.post("/hooks")
            async def hook(request: Request) -> Response:
                delivery = await doorman.deliveries.verify(request.headers, await request.body())
                ...
            ```

        Raises `Unauthenticated` (401) unless the `Authorization` header holds one bearer token Keycloak issued to
        `doorman-callbacks` for this app alone (see `Keys.callback`), and the body is a JSON object with the six fields
        of a `Delivery`. Answer that with a 401. The error never holds the token or the body. The token does not seal
        the body, and can be replayed to this app until it expires (5 minutes): serve the endpoint over HTTPS.
        """
        await self._keys.callback(bearer(headers))
        delivery = read(body)
        if delivery is None:
            raise Unauthenticated(REFUSED)
        return delivery


def bearer(headers: Mapping[str, str]) -> str:
    """The one bearer token in the `Authorization` header, whatever the case of its name and scheme; `Unauthenticated`
    without one, or with the header given twice."""
    try:
        values = [value for name, value in headers.items() if isinstance(name, str) and name.lower() == "authorization"]
    except (AttributeError, TypeError, ValueError):
        values = []
    parts = values[0].split() if len(values) == 1 and isinstance(values[0], str) else []
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise Unauthenticated("A delivery carries one bearer token in its Authorization header.")
    return parts[1]


def read(body: bytes | str) -> Delivery | None:
    """The delivery in the body, or `None` when it is not one; nothing raised here can hold the body."""
    try:
        parsed = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict) or "payload" not in parsed:
        return None
    texts = {name: parsed.get(name) for name in TEXT_FIELDS}
    attempt = parsed.get("attempt")
    if not all(isinstance(text, str) for text in texts.values()) or not isinstance(attempt, int) or isinstance(attempt, bool):
        return None
    return Delivery(**texts, payload=parsed["payload"], attempt=attempt)
