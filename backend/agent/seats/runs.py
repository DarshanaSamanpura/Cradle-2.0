"""Every agent run, recorded — why it ran, how it ended, what it used.

DERIVED FROM docs/reference/AGENT-RUNTIME.md ("What an agent's runs record") and
CRADLE-DECISIONS.md #89.

A run is one wake-up of an agent seat — by an event, a schedule or a pile — or
one chat turn with it. The seat runtime and the chat handler open a ``RunMeter``
for it; while the run goes on, the model client counts each round and its
tokens into the meter (``agent/runtime/metering.py``) and the tool adapter
counts each tool call and each write, all through one context variable, so
nothing in between has to carry it. The row is written in two short units of
work, at the start and at the end; recording never fails a run.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from agent import transactions
from agent.transactions import connection, transactional

log = logging.getLogger(__name__)

#: Why a run happened.
TRIGGERS = ("event", "schedule", "sweep", "chat")
#: How a run ended.
OUTCOMES = ("done", "failed", "timed_out", "refused")


@dataclass
class RunMeter:
    """What one run used, counted as it goes."""

    seat_id: str
    run_id: str | None = None
    trigger: str = "event"
    rounds: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    tool_calls: int = 0
    writes: int = 0
    timed_out: bool = False
    #: Why the run was turned away, when it was: ``tokens`` (#90).
    refused_why: str | None = None
    #: The agent acting in the run, once built — what a model round is checked
    #: against (``runtime/metering.py``).
    principal: Any = None
    #: The inbox items the run raised, in order: approvals its calls were sent to,
    #: questions it asked (CRADLE-DECISIONS.md #113).
    raised: list[str] = field(default_factory=list)

    def add_round(self, tokens_in: int, tokens_out: int) -> None:
        self.rounds += 1
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out

    def add_call(self, wrote: bool) -> None:
        self.tool_calls += 1
        self.writes += int(wrote)


_current: ContextVar[RunMeter | None] = ContextVar("cradle_run", default=None)


def current() -> RunMeter | None:
    """The run this code is part of, if any."""
    return _current.get()


def bind(meter: RunMeter) -> None:
    """Make ``meter`` the current run in this context — for a context made to run
    one turn in (``runtime/session.py``)."""
    _current.set(meter)


@contextmanager
def metering(meter: RunMeter) -> Iterator[RunMeter]:
    """``meter`` is the current run inside the block."""
    token = _current.set(meter)
    try:
        yield meter
    finally:
        _current.reset(token)


def trigger_of(event_key: str) -> str:
    """A wake-up's trigger, from the key the runtime gave it."""
    from agent.seats.schedules import SCHEDULE_DUE
    from agent.seats.sweep import SWEEP_PREFIX

    if event_key == SCHEDULE_DUE:
        return "schedule"
    return "sweep" if event_key.startswith(SWEEP_PREFIX) else "event"


@dataclass(frozen=True)
class RunStart:
    seat_id: str
    trigger: str
    event_key: str | None = None
    case_ref: str | None = None
    correlation_id: str | None = None
    #: The person who asked, for a chat run (CRADLE-DECISIONS.md #99).
    requested_by: str | None = None
    #: The AG-UI thread and run a chat run answers, as the client named them (#112).
    agui_thread_id: str | None = None
    agui_run_id: str | None = None
    #: The person's message the run answered, by its AG-UI id (#113).
    agui_message_id: str | None = None


def start(run: RunStart) -> RunMeter:
    """Record that a run began; its meter, carrying the row's id."""
    meter = RunMeter(run.seat_id, trigger=run.trigger)
    if not transactions.available():
        return meter  # no database (single-fabric): nothing to record
    try:
        meter.run_id = _insert(run)
    except Exception:  # noqa: BLE001 — the record is for people; the run goes on
        log.exception("could not record the start of a run for seat %s", run.seat_id)
    return meter


def outcome(meter: RunMeter) -> str:
    """How a run that returned ended."""
    if meter.refused_why is not None:
        return "refused"
    return "timed_out" if meter.timed_out else "done"


def quiet(meter: RunMeter, ended: str) -> bool | None:
    """What this run says about its case for the sweep's back-off (#91): a sweep
    run that ended with nothing written was quiet; a write, or an event about the
    case, starts the count over; anything else leaves it."""
    if meter.writes > 0 or meter.trigger == "event":
        return False
    if meter.trigger == "sweep" and ended == "done":
        return True
    return None


def finish(meter: RunMeter, ended: str) -> None:
    """Record how the run ended and what it used."""
    if meter.run_id is None:
        return
    try:
        _update(meter, ended)
    except Exception:  # noqa: BLE001
        log.exception("could not record the end of run %s", meter.run_id)


def refuse_for_compute(meter: RunMeter, over: Any) -> None:
    """Turn the run away at its seat's compute budget and tell the owner — one
    ``budget`` item per seat and period, shared with the gate's own (#90)."""
    from agent.authz.limits import BudgetExhausted
    from agent.services.inbox._refusals import raise_refusal

    meter.refused_why = "tokens"
    if meter.principal is None:
        return
    try:
        raise_refusal(meter.principal, BudgetExhausted("model", over.budget, over.spent,
                                                       meter.seat_id, {}))
    except Exception:  # noqa: BLE001 — the run is refused either way
        log.exception("could not tell the owner of seat %s its compute budget is spent",
                      meter.seat_id)


@transactional
def _insert(run: RunStart) -> str:
    run_id = uuid.uuid4()
    with connection().cursor() as cur:
        cur.execute(
            "INSERT INTO seat_runs (id, seat_id, tenant_id, trigger, event_key, case_ref, "
            "correlation_id, requested_by, agui_thread_id, agui_run_id, agui_message_id) "
            "SELECT %s, p.id, p.tenant_id, %s, %s, %s, %s, %s, %s, %s, %s "
            "FROM positions p WHERE p.id = %s",
            (run_id, run.trigger, run.event_key, run.case_ref, run.correlation_id,
             _person(run.requested_by), run.agui_thread_id, run.agui_run_id,
             run.agui_message_id, uuid.UUID(run.seat_id)),
        )
    return str(run_id)


def _person(user_id: str | None) -> uuid.UUID | None:
    """Who asked, when it is a person's id — a single-user chat has none."""
    try:
        return None if user_id is None else uuid.UUID(user_id)
    except ValueError:
        return None


@transactional
def _update(meter: RunMeter, ended: str) -> None:
    with connection().cursor() as cur:
        cur.execute(
            "UPDATE seat_runs SET finished_at = now(), outcome = %s, refused_why = %s, "
            "llm_rounds = %s, tokens_in = %s, tokens_out = %s, tool_calls = %s, writes = %s, "
            "raised_items = %s WHERE id = %s",
            (ended, meter.refused_why, meter.rounds, meter.tokens_in, meter.tokens_out,
             meter.tool_calls, meter.writes, [uuid.UUID(i) for i in meter.raised] or None,
             uuid.UUID(meter.run_id or "")),
        )


@dataclass(frozen=True)
class ChatThread:
    """One person's AG-UI thread with one seat (CRADLE-DECISIONS.md #112)."""

    seat_id: str
    person: str
    thread_id: str


@transactional
def raised_last(thread: ChatThread) -> list[str]:
    """The items the thread's latest run raised — what its next run must answer
    (an AG-UI interrupt belongs to the run it ended, #113)."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT raised_items FROM seat_runs WHERE seat_id = %s AND requested_by = %s "
            "AND agui_thread_id = %s AND finished_at IS NOT NULL "
            "ORDER BY started_at DESC LIMIT 1",
            (uuid.UUID(thread.seat_id), _person(thread.person), thread.thread_id))
        row = cur.fetchone()
    return [] if row is None or row["raised_items"] is None else [
        str(i) for i in row["raised_items"]]


@transactional
def answered_message(thread: ChatThread) -> str | None:
    """The id of the last message of the person's a run of the thread answered."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT agui_message_id FROM seat_runs WHERE seat_id = %s AND requested_by = %s "
            "AND agui_thread_id = %s AND agui_message_id IS NOT NULL "
            "ORDER BY started_at DESC LIMIT 1",
            (uuid.UUID(thread.seat_id), _person(thread.person), thread.thread_id))
        row = cur.fetchone()
    return None if row is None else str(row["agui_message_id"])


@transactional
def raised_ever(thread: ChatThread) -> set[str]:
    """Every item any run of the thread raised — so a resume that answers one
    already answered is recognised, not refused."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT DISTINCT unnest(raised_items) AS item FROM seat_runs "
            "WHERE seat_id = %s AND requested_by = %s AND agui_thread_id = %s",
            (uuid.UUID(thread.seat_id), _person(thread.person), thread.thread_id))
        return {str(r["item"]) for r in cur.fetchall()}


@transactional
def purge(keep_days: int, batch: int = 5000) -> int:
    """Forget runs older than ``keep_days``, at most ``batch`` at a time."""
    with connection().cursor() as cur:
        cur.execute(
            "DELETE FROM seat_runs WHERE id IN (SELECT id FROM seat_runs "
            "WHERE started_at < now() - make_interval(days => %s) LIMIT %s)",
            (keep_days, batch),
        )
        return cur.rowcount
