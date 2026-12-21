"""A fill — what the Screen Assistant put into the open form, checked and recorded.

DERIVED FROM CRADLE-DECISIONS.md #100. A fill is an event on the chat stream, not a
round trip: ``fill_form`` (``agent/runtime/fill_tool.py``) keeps only fields the open
form lists, keeps what the person typed unless they asked to replace it, records the
rest here and queues a ``fill`` event for the screen. The record is what Undo marks
and, later, what a person's correction is compared with.

The turn's scope reaches the tool through a context variable the chat handler binds
for a screen turn, so nothing between them has to carry it.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from psycopg.types.json import Jsonb

from agent.chat import FILL, StreamEvent
from agent.screens.description import ScreenForm
from agent.transactions import connection, transactional

MAX_VALUE = 2_000
MAX_SOURCE = 200
NOT_ON_FORM = "not a field of this form"
TYPED = "the person typed it; they did not ask to replace it"
NOT_A_VALUE = "a value is text, a number, true/false or empty"
TOO_LONG = f"a value is at most {MAX_VALUE:,} characters"


@dataclass
class FillScope:
    """One screen turn: who asked, on which seat, with which form open, and the
    events queued for the stream."""

    seat_id: str
    requested_by: str
    form: ScreenForm
    #: The fields the declared form lets the assistant fill (#101); None: any it shows.
    fillable: frozenset[str] | None = None
    outbox: list[Any] = field(default_factory=list)


_scope: ContextVar[FillScope | None] = ContextVar("cradle_fill_scope", default=None)


def scope() -> FillScope | None:
    """The screen turn this code runs in, if any."""
    return _scope.get()


def bind(turn: FillScope) -> None:
    """Make ``turn`` current in this context — for the context a turn runs in."""
    _scope.set(turn)


def _why_not(form: ScreenForm, name: str, value: Any, replace: set[str],
             fillable: frozenset[str] | None) -> str | None:
    on_form = form.field(name)
    if on_form is None or (fillable is not None and name not in fillable):
        return NOT_ON_FORM
    if on_form.typed_by_person and name not in replace:
        return TYPED
    if value is not None and not isinstance(value, (str, int, float, bool)):
        return NOT_A_VALUE
    if isinstance(value, str) and len(value) > MAX_VALUE:
        return TOO_LONG
    return None


def check(form: ScreenForm, proposed: dict[str, Any], replace: list[str],
          fillable: frozenset[str] | None = None,
          ) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    """The fields kept, as ``name -> {value, source}``, and those dropped, each with
    why. ``proposed`` maps a name to ``{value, source}`` or to a bare value; with
    ``fillable``, only those of the form's fields may be filled."""
    kept: dict[str, dict[str, Any]] = {}
    dropped: list[dict[str, str]] = []
    for name, given in proposed.items():
        entry = given if isinstance(given, dict) else {"value": given}
        value = entry.get("value")
        why = _why_not(form, name, value, set(replace), fillable)
        if why is not None:
            dropped.append({"name": name, "why": why})
            continue
        kept[name] = {"value": value, "source": str(entry.get("source") or "")[:MAX_SOURCE]}
    return kept, dropped


@transactional
def record(turn: FillScope, fields: dict[str, dict[str, Any]]) -> str:
    """Record a fill; its id. The person must be a user (a UUID id)."""
    person = uuid.UUID(turn.requested_by)
    with connection().cursor() as cur:
        cur.execute(
            "INSERT INTO screen_fills (seat_id, tenant_id, requested_by, form_id, fields) "
            "SELECT p.id, p.tenant_id, %s, %s, %s FROM positions p WHERE p.id = %s "
            "RETURNING id",
            (person, turn.form.id, Jsonb(fields), uuid.UUID(turn.seat_id)))
        row = cur.fetchone()
    if row is None:
        raise LookupError(f"seat {turn.seat_id} does not exist")
    return str(row["id"])


def fill(turn: FillScope, proposed: dict[str, Any], replace: list[str]) -> dict[str, Any]:
    """Check, record and queue one fill; what the model is told back."""
    kept, dropped = check(turn.form, proposed, replace, turn.fillable)
    if not kept:
        return {"filled": [], "dropped": dropped,
                "note": "nothing was filled; the form is unchanged"}
    fill_id = record(turn, kept)
    turn.outbox.append(StreamEvent(FILL, {"fill_id": fill_id, "form_id": turn.form.id,
                                            "fields": kept}))
    return {"fill_id": fill_id, "filled": sorted(kept), "dropped": dropped,
            "note": "the fields are filled on the person's screen; they check and save"}
