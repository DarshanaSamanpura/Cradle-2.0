"""The compute budget — an agent seat's model tokens, and what happens at the cap.

DERIVED FROM CRADLE-DECISIONS.md #90 (the developer, 2026-10-18: "the default
behavior is to stop them, but still application developer can override it ...
and may facilitate this settings to admins through UI so they can override each
agent").

Every model round of an agent seat's run adds its input and output tokens to the
built-in ledger metric ``tokens`` (``ledger.TOKENS``), in a short unit of its own
after the round — tokens are known only once the provider answers, so they are
recorded, not reserved. A ``tokens`` budget is set like any other
(``org_agent:set_budget``).

At the cap the seat **stops** or is only **measured**. The application decides
the default (``COMPUTE_AT_CAP``, ``stop`` unless set); a seat's own
``positions.compute_at_cap`` overrides it (``org_agent:set_compute_policy``).
Stopping means: no new run starts (``SeatRuntime.process`` and the seat's chat
check first), a run going on is refused its next model round, and capability
calls are refused at the gate like any spent budget — one ``budget`` item to the
owner per period. Measured means counted and warned about, never stopped.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from agent.authz import ledger
from agent.authz.permissions import Budget, Permissions

log = logging.getLogger(__name__)

STOP = "stop"
MEASURE = "measure"
CHOICES = (STOP, MEASURE)

_default = STOP


def configure(default: str) -> None:
    """The application's own choice, from ``COMPUTE_AT_CAP``."""
    global _default
    if default not in CHOICES:
        raise ValueError(f"COMPUTE_AT_CAP is one of {', '.join(CHOICES)}")
    _default = default


def default() -> str:
    return _default


def at_cap(permissions: Permissions | None) -> str:
    """What this seat does at its ``tokens`` cap: its own choice, or the application's."""
    own = None if permissions is None else permissions.compute_at_cap
    return own or _default


def binding(permissions: Permissions) -> tuple[Budget, ...]:
    """The budgets that stop this seat: all of them, less ``tokens`` when it is
    only measured."""
    if at_cap(permissions) == STOP:
        return permissions.budgets
    return tuple(b for b in permissions.budgets if b.metric != ledger.TOKENS)


@dataclass(frozen=True)
class Spent:
    """A ``tokens`` budget the seat has reached."""

    budget: Budget
    spent: float


class ComputeExhausted(Exception):
    """A run asked for a model round with its seat's compute budget spent."""

    def __init__(self, over: Spent) -> None:
        super().__init__(f"the {ledger.ADJECTIVE[over.budget.period]} compute budget is spent "
                         f"({over.spent:g} of {over.budget.cap:g} tokens)")
        self.over = over


#: What the agent says when it is stopped at its compute budget.
STOPPED = ("I have reached my compute budget, so I cannot work on this now. My owner has "
           "been told; I will carry on when it is raised or the period turns.")


def exhausted(seat_id: str, permissions: Permissions | None) -> Spent | None:
    """The ``tokens`` budget this seat has reached, if it is one that stops it."""
    if permissions is None or at_cap(permissions) != STOP:
        return None
    caps = [b for b in permissions.budgets if b.metric == ledger.TOKENS]
    return _over(seat_id, caps) if caps else None


def _over(seat_id: str, caps: Sequence[Budget]) -> Spent | None:
    from agent.transactions import connection, unit_of_work

    with unit_of_work(), connection().cursor() as cur:
        totals = ledger.lock_and_read(cur, seat_id, (), (ledger.TOKENS,))
    for budget in caps:
        spent = totals[budget.period].get(ledger.TOKENS, 0.0)
        if spent >= budget.cap:
            return Spent(budget, spent)
    return None


def record(seat_id: str, tokens: int) -> None:
    """Add a round's tokens to the seat's day, week and month. Never fails the run."""
    if tokens <= 0:
        return
    from agent.transactions import connection, unit_of_work

    try:
        with unit_of_work(), connection().cursor() as cur:
            ledger.add(cur, seat_id, {ledger.TOKENS: float(tokens)})
    except Exception:  # noqa: BLE001 — the run goes on; the next round is counted
        log.exception("could not count %d tokens for seat %s", tokens, seat_id)
