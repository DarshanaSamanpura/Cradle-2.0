"""``fill_form`` — the Screen Assistant fills the form the person has open.

DERIVED FROM CRADLE-DECISIONS.md #100. A runtime tool, not a capability: it changes
no business record, only what the person's own screen shows before they save it as
themselves. It is offered only on a screen turn with a form open, always on, and
everything it does is in ``agent/screens/fills.py``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from hippodb_agent.tools.base import BaseTool

from agent.screens import fills

log = logging.getLogger(__name__)

NAME = "fill_form"


class FillForm(BaseTool):
    """Fill fields of the open form on the person's screen."""

    name = NAME
    description = (
        "Fill fields of the form open on the person's screen. Give only fields the form "
        "lists and you have a value for, each with where the value came from. A field "
        "the person typed is kept unless you name it in `replace` because they asked. "
        "The person checks the fields and saves; nothing is saved by this tool.")
    input_schema = {
        "type": "object",
        "properties": {
            "fields": {
                "type": "object",
                "description": "Field name -> {value, source}.",
                "additionalProperties": {
                    "type": "object",
                    "properties": {"value": {}, "source": {"type": "string"}},
                    "required": ["value"],
                },
            },
            "replace": {"type": "array", "items": {"type": "string"},
                        "description": "Fields the person typed and asked you to replace."},
        },
        "required": ["fields"],
    }
    always_on = True

    async def execute(self, inp: dict) -> Any:
        turn = fills.scope()
        if turn is None:
            return {"error": "no form is open on the person's screen"}
        proposed = inp.get("fields")
        replace = inp.get("replace") or []
        if not isinstance(proposed, dict) or not isinstance(replace, list):
            return {"error": "fields is an object of name -> {value, source}; "
                             "replace a list of names"}
        try:
            return await asyncio.to_thread(fills.fill, turn, proposed,
                                           [str(r) for r in replace])
        except Exception:  # noqa: BLE001 — the turn goes on; the model says it failed
            log.exception("recording a fill for seat %s failed", turn.seat_id)
            return {"error": "the fill could not be recorded; nothing was filled"}
