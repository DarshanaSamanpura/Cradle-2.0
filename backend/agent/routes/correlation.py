"""Per-request correlation — every event from one HTTP request shares an id.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Data in the body, enforced at
delivery"). The id itself lives in ``agent/events/correlation.py``; this is the
HTTP adapter that opens a scope per request.

A well-formed inbound ``X-Request-ID`` is adopted, so a request traced through a
gateway keeps one id end to end; anything else is replaced. The id is echoed on
the response either way, so a client can quote it when reporting a problem.

Pure ASGI rather than ``BaseHTTPMiddleware``: the latter runs the endpoint in a
separate task, and the AG-UI chat stream is exactly where that is known to cause
trouble.
"""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from agent.events import correlation

_HEADER = b"x-request-id"


class CorrelationMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inbound = dict(scope.get("headers") or []).get(_HEADER)
        requested = inbound.decode("latin-1") if inbound else None
        with correlation.scope(requested) as correlation_id:

            async def send_with_id(message: Message) -> None:
                if message["type"] == "http.response.start":
                    headers = [h for h in message.get("headers", []) if h[0].lower() != _HEADER]
                    headers.append((_HEADER, correlation_id.encode("latin-1")))
                    message = {**message, "headers": headers}
                await send(message)

            await self.app(scope, receive, send_with_id)
