"""AG-UI events served as Server-Sent Events (CRADLE-DECISIONS.md #112).

When the person goes away mid-run the stream stops sending, but the turn is read to
its end: the agent finishes what it started, and its memory and run record with it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from ag_ui.core import BaseEvent
from ag_ui.encoder import EventEncoder
from fastapi import Request
from fastapi.responses import StreamingResponse

#: The stream's media type — what ``EventEncoder()`` writes with no ``Accept`` given.
SSE = "text/event-stream"


def stream(request: Request, events: AsyncIterator[BaseEvent]) -> StreamingResponse:
    """``events`` as an SSE response, encoded by AG-UI's own encoder."""
    encoder = EventEncoder()

    async def body() -> AsyncIterator[str]:
        # make audit Task 3: keep reading the turn when the person leaves
        stream_alive = True
        async for event in events:
            if stream_alive and await request.is_disconnected():
                stream_alive = False
            if stream_alive:
                yield encoder.encode(event)

    return StreamingResponse(body(), media_type=SSE,
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
