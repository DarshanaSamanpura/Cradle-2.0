"""How much a chat run may carry, in and out (CRADLE-DECISIONS.md #112).

The server protects itself and the screen from oversized input and output rather
than trusting a client or a library to: a run's request is read with a cap before
anything is parsed (an AG-UI client may send a whole history, which Cradle reads
none of), and what a run sends back is bounded too.

In: the request at most ``MAX_RUN_BYTES`` (413 past it, nothing read further); the
person's message at most ``MAX_MESSAGE_CHARS``; at most ``MAX_CONTEXT`` context
entries and ``MAX_RESUME`` answers (422 past them).

Out: at most ``MAX_INTERRUPTS`` interrupts a run (the rest wait in the inbox, and
the agent is told so); a proposal's arguments at most ``MAX_ARGUMENTS_BYTES`` on a
card — past it the card says to decide in the inbox, so nobody approves what they
cannot see.
"""

from __future__ import annotations

from ag_ui.core import RunAgentInput
from fastapi import HTTPException, Request
from pydantic import ValidationError

from agent.services.errors import Invalid

MAX_RUN_BYTES = 512 * 1024
MAX_MESSAGE_CHARS = 20_000
MAX_CONTEXT = 10
MAX_RESUME = 50
MAX_INTERRUPTS = 20
MAX_ARGUMENTS_BYTES = 8 * 1024


async def read_run(request: Request) -> RunAgentInput:
    """The run a request carries, read with the cap — a FastAPI dependency."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_RUN_BYTES:
        raise _too_large()
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_RUN_BYTES:
            raise _too_large()
    try:
        return RunAgentInput.model_validate_json(bytes(body))
    except ValidationError as err:
        raise Invalid(f"not an AG-UI run: {err.errors()[0]['msg']}") from err


def _too_large() -> HTTPException:
    return HTTPException(status_code=413, detail=f"a chat run is at most "
                                                 f"{MAX_RUN_BYTES // 1024} KB")
