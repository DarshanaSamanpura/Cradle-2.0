"""The reference seat handler — an agent seat doing its job when an event, or one
of its schedules, wakes it.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §5–§6, docs/guides/BACKEND-RECIPES.md →
"Running agents on events", AGENT.md §7 → Models (``SEAT_MODEL``) and
CRADLE-DECISIONS.md #45.

The seat runtime calls it on a worker thread, outside any transaction, with the
case claimed. Each wake-up runs one turn on its own event loop, with a fresh
HippoDb client: an async client cannot outlive the loop it was made on. The
agent gets the event's ids only, reads the record through its tools, and acts
only through ``work.call`` — the same gate, limits, ledger and risk gate as
every agent call. Long runs renew the claim on every tool call. A schedule's
wake-up carries its instruction instead, read here by the runtime, never by the
model (``agent/seats/schedules.py``).
"""

from __future__ import annotations

import asyncio
import logging
from zoneinfo import ZoneInfo

from agent.runtime import document_tools
from agent.runtime.embeddings import build_embedder
from agent.runtime.prompts import schedule_message, seat_prompt, wake_message
from agent.runtime.seat_context import SeatContext
from agent.runtime.session import SessionSpec, Turn, open_session, run_turn
from agent.runtime.tools import GatedTool
from agent.seats.profile import SeatProfile, seat_profile
from agent.seats.runtime import SeatWork, Wake
from agent.seats.schedules import SCHEDULE_DUE, scheduled_work
from agent.settings import Settings

log = logging.getLogger(__name__)


class ReferenceSeatHandler:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._embedder = build_embedder(settings)

    def __call__(self, work: SeatWork) -> None:
        profile = seat_profile(work.wake.seat_id)
        if profile is None:
            log.warning("seat %s has no live profile or fabric — wake-up dropped",
                        work.wake.seat_id)
            return
        message = _message(work.wake)
        if message is None:
            log.info("schedule %s was deleted before its run — nothing to do",
                     work.wake.entity_id)
            return
        summary = asyncio.run(self._run(work, profile, message))
        log.info("seat %s on %s: %s", work.wake.seat_id, work.wake.case_ref, summary[:300])

    async def _run(self, work: SeatWork, profile: SeatProfile, message: str) -> str:
        gated = [GatedTool(t, lambda name, args: work.call(name, **args), on_call=work.renew)
                 for t in work.adapter.tools(work.principal)]
        tools = [*gated, *await document_tools.for_seat(work.wake.seat_id, self._embedder)]
        spec = SessionSpec(profile.fabric, seat_prompt(profile.title, profile.job), tools,
                           model=self._settings.seat_model,
                           context=SeatContext(lambda: work.principal, work.adapter.tools,
                                               work.wake.case_ref))
        try:
            session = await open_session(self._settings, spec)
        except TimeoutError:
            log.exception("seat %s: building its agent timed out", work.wake.seat_id)
            return ""
        wake = work.wake
        turn = Turn(message, history_key=wake.case_ref,
                    timeout=self._settings.seat_run_timeout_s)
        try:
            return "".join([chunk async for chunk in run_turn(session, self._settings, turn)
                            if isinstance(chunk, str)])
        finally:
            await session.hippo.close()


def _message(wake: Wake) -> str | None:
    """The turn's opening: the event's ids, or the schedule's instruction."""
    if wake.event_key != SCHEDULE_DUE:
        return wake_message(wake.event_key, wake.case_ref, wake.entity_id)
    work = scheduled_work(wake.seat_id, wake.entity_id)
    if work is None:
        return None
    due = ("now" if work.due_at is None
           else f"{work.due_at.astimezone(ZoneInfo(work.timezone)):%A %d %B %Y %H:%M} "
                f"({work.timezone})")
    return schedule_message(work.instruction, due)
