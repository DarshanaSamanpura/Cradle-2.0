"""``ask_screen_assistant`` — a buddy consults the company's Screen Assistant.

DERIVED FROM CRADLE-DECISIONS.md #115 (B5, decided with the developer on
2026-11-04: Option C — the Screen Assistant as an AG-UI subagent). The one named
exception to #17: a buddy → the Screen Assistant, never any other pair, one way.

A runtime tool, not a capability: it does nothing a person could not — it asks the
Screen Assistant what the person could have asked it themselves, **as the person**
(#104): read only, its fills and Undo the person's. On a buddy's turn sent from a
screen the person may ask about, it runs one Screen Assistant turn with the
person's own words and screen — the buddy's note, if any, a separate labelled line
— streaming what it says into the buddy's run under a ``subagent_run_id``
(``agent/agui/events.py``), so the person reads the Screen Assistant's answer
directly, attributed to it. Its answer then returns to the buddy as this tool's
result, and the buddy carries on or adds nothing. Once per message. The Screen
Assistant's run is recorded on its own seat, requested by the person, in the
buddy's thread and run.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from hippodb_agent.tools.base import BaseTool

from agent.agui.activity import CONSULT_TOOL
from agent.chat import (
    CONSULT_CHUNK,
    CONSULT_FAILED,
    CONSULT_FINISHED,
    CONSULT_STARTED,
    Refusal,
    StreamEvent,
)

log = logging.getLogger(__name__)

NAME = CONSULT_TOOL
#: Who the person sees answering.
SUBAGENT = "Screen Assistant"
NOTE_LINE = "A note from the person's own assistant, which asked you on their behalf:"
#: What the buddy is told when there is nobody to consult.
NO_SCREEN = ("the person did not ask from a screen, or may not ask the Screen Assistant — "
             "answer yourself, or tell them to ask from the Assistant panel")
ONCE = ("you already asked the Screen Assistant about this message — answer from what it "
        "said; ask again only when the person sends another message")
MAX_ANSWER = 4000

#: One Screen Assistant turn for the text given — the chat handler's respond.
Run = Callable[[str], AsyncIterator[Any]]


@dataclass
class ConsultScope:
    """What one buddy turn may consult with: the Screen Assistant's turn, the
    person's own words, and the buddy's outbox."""

    run: Run
    message: str
    outbox: list[StreamEvent] = field(default_factory=list)
    used: bool = False


_scope: ContextVar[ConsultScope | None] = ContextVar("cradle_consult_scope", default=None)


def scope() -> ConsultScope | None:
    return _scope.get()


def bind(consult: ConsultScope) -> None:
    """Set for one buddy turn, in the turn's own context (``Turn.bind``)."""
    _scope.set(consult)


def asked(message: str, note: str | None) -> str:
    """What the Screen Assistant reads: the person's words untouched, and the buddy's
    note on a line of its own, labelled, when it gave one."""
    note = (note or "").strip()
    return message if not note else f"{message}\n\n{NOTE_LINE}\n{note}"


class AskScreenAssistant(BaseTool):
    """Ask the company's Screen Assistant, as the person, about the screen they are on."""

    name = NAME
    description = (
        "Ask the company's Screen Assistant about the screen the person is on: how to do "
        "something in this application, what a field means, or to fill the form open on "
        "their screen. It answers the person directly, as the person — you do not need to "
        "repeat what it says — and its answer comes back to you. Pass the person's message "
        "as it is; add a short `note` only to say which part to answer. Once per message.")
    input_schema = {
        "type": "object",
        "properties": {"note": {
            "type": "string", "maxLength": 500,
            "description": "Optional: which part of the person's message to answer."}},
    }
    always_on = True

    async def execute(self, inp: dict) -> Any:
        consult = scope()
        if consult is None:
            return {"error": NO_SCREEN}
        if consult.used:
            return {"error": ONCE}
        consult.used = True
        note = inp.get("note") if isinstance(inp.get("note"), str) else None
        return await _consult(consult, asked(consult.message, note))


async def _consult(consult: ConsultScope, text: str) -> dict[str, Any]:
    run_id = str(uuid.uuid4())
    said: list[str] = []
    consult.outbox.append(StreamEvent(CONSULT_STARTED, {"subagent_run_id": run_id,
                                                        "name": SUBAGENT}))
    try:
        async for chunk in consult.run(text):
            if isinstance(chunk, Refusal):
                return _failed(consult, run_id, str(chunk), chunk.code)
            if isinstance(chunk, str):
                said.append(chunk)
            consult.outbox.append(StreamEvent(CONSULT_CHUNK, {"subagent_run_id": run_id,
                                                              "chunk": chunk}))
    except Exception:  # noqa: BLE001 — the buddy's turn goes on; it says the consult failed
        log.exception("consulting the Screen Assistant failed")
        return _failed(consult, run_id, "The Screen Assistant could not answer.", "failed")
    answer = "".join(said)
    consult.outbox.append(StreamEvent(CONSULT_FINISHED, {"subagent_run_id": run_id}))
    return {"shown_to_person": True, "screen_assistant_said": answer[:MAX_ANSWER]}


def _failed(consult: ConsultScope, run_id: str, message: str, code: str) -> dict[str, Any]:
    consult.outbox.append(StreamEvent(CONSULT_FAILED, {"subagent_run_id": run_id,
                                                       "message": message, "code": code}))
    return {"error": f"The Screen Assistant could not answer: {message}"}
