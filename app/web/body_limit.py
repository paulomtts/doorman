import json
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

MOST_BODY = 256 * 1024
"""The largest request body any route but `/logs` takes, in bytes: far above the largest a call may send (a definition
with its logo, a list of a hundred)."""
TOO_LARGE = "The request body is larger than 256 KiB."
OWN_LIMIT = ("/logs",)
"""Paths that read their body themselves, under a limit of their own."""

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]


class BodyLimit:
    """Reads a request's whole body, up to `MOST_BODY`, before the app sees the request: before a token is checked or
    anything is parsed. A larger body, whether its `Content-Length` says so or it arrives in chunks, is answered 413
    without reading the rest."""

    def __init__(self, app: App, most: int = MOST_BODY):
        self._app, self._most = app, most

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in OWN_LIMIT:
            await self._app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > self._most):
            await _too_large(send)
            return
        body, more = bytearray(), True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return
            body += message.get("body", b"")
            if len(body) > self._most:
                await _too_large(send)
                return
            more = message.get("more_body", False)
        await self._app(scope, _replay(bytes(body), receive), send)


def _replay(body: bytes, receive: Receive) -> Receive:
    """Gives the body read, once, then whatever comes after it, such as the client going away."""
    given = False

    async def replayed() -> Message:
        nonlocal given
        if given:
            return await receive()
        given = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replayed


async def _too_large(send: Send) -> None:
    content = json.dumps({"detail": TOO_LARGE}).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(content)).encode()), (b"connection", b"close")]
    await send({"type": "http.response.start", "status": 413, "headers": headers})
    await send({"type": "http.response.body", "body": content})
