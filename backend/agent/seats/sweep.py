"""The sweep — what events missed, found by the records' state.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §7, §8 and CRADLE-DECISIONS.md #32.

A job on the job runner. For every live subscription with a pile it runs the
pile as the seat, and for each waiting case:

* raises a ``stuck`` item once per episode, if the case has waited longer than
  the subscription allows;
* queues a wake-up — through the same queue, workers and claims as events, so a
  case reached both ways runs once — unless the seat finished a run on it within
  the backoff, or the case is **waiting**: on a person, while the inbox item its
  seat raised is still open, or outside, until the time the agent gave
  (CRADLE-DECISIONS.md #69). Waking it would only raise the same request again.

A case waiting on a person raises no ``stuck`` item either: the person's item is
already in front of them, and moves up the chart on its own deadline.

Each pile is read in its own short transaction and bounded; a pile that fails is
logged and skipped, and the other piles still run. Nothing slow happens here:
the agents run on the runtime's workers.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from agent import business_time
from agent.authz import Principal
from agent.seats import control, piles
from agent.seats.runtime import SeatRuntime, Wake
from agent.services.inbox._stuck import raise_stuck
from agent.toolkits.adapter import AgentUnavailable
from agent.transactions import connection, transactional

log = logging.getLogger(__name__)

#: A sweep's wake-up key: the prefix, then the pile.
SWEEP_PREFIX = "sweep:"


@dataclass(frozen=True)
class _Swept:
    seat_id: str
    agent_id: str
    title: str
    parent: uuid.UUID
    tenant_id: str | None
    pile: str
    stuck_after_hours: int | None
    #: Stopped (#92): its stuck alarms still go to its owner; it is not woken.
    stopped: bool = False


@transactional
def _subscriptions() -> list[_Swept]:
    with connection().cursor() as cur:
        cur.execute(
            "SELECT DISTINCT ON (s.seat_id, s.pile) s.seat_id, h.holder_id, p.title, "
            "  p.reports_to, p.tenant_id, s.pile, s.stuck_after_hours, "
            "  NOT (" + control.RUNNING + ") AS stopped "  # nosec B608 — fixed text
            "FROM seat_subscriptions s JOIN positions p ON p.id = s.seat_id "
            "  AND p.retired_at IS NULL AND p.seat_type = 'agent' "
            "JOIN position_holders h ON h.position_id = s.seat_id AND h.until IS NULL "
            "WHERE s.retired_at IS NULL AND s.pile IS NOT NULL "
            "ORDER BY s.seat_id, s.pile, s.stuck_after_hours")
        return [_Swept(str(r["seat_id"]), str(r["holder_id"]), r["title"],
                       uuid.UUID(str(r["reports_to"])),
                       None if r["tenant_id"] is None else str(r["tenant_id"]), r["pile"],
                       r["stuck_after_hours"], r["stopped"]) for r in cur.fetchall()]


@transactional
def _entries(name: str, seat: Principal, batch: int) -> list[tuple[str, datetime | date | None]]:
    function = piles.get(name)
    if function is None:
        log.warning("pile %s is subscribed but not declared — skipped", name)
        return []
    out: list[tuple[str, datetime | date | None]] = []
    for entity_id, since in function(connection(), seat):
        out.append((str(entity_id), since))
        if len(out) >= batch:
            break
    return out


@dataclass(frozen=True)
class Backoff:
    """How long after a run the sweep leaves a case alone: ``minutes``, doubled
    for each quiet run in a row, at most ``max_minutes`` (CRADLE-DECISIONS.md #91)."""

    minutes: int = 60
    max_minutes: int = 24 * 60


#: Doubling stops mattering long before this; it keeps power() small.
_MAX_DOUBLINGS = 20


@transactional
def _left_alone(seat_id: str, case_refs: Sequence[str], backoff: Backoff,
                ) -> tuple[set[str], set[str]]:
    """The cases the sweep must not wake — being worked, just looked at, or waiting —
    and, of those, the ones waiting on a person. A person wait counts only while
    its item is really still open, so a missed clear can never strand a case. A
    case whose sweep runs keep finding nothing is looked at less and less often."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT c.case_ref, (c.waiting_on = 'person' AND i.state = 'open') AS on_person, "
            "  (c.expires_at > now() OR c.finished_at > now() - make_interval(mins => "
            "     LEAST(%s * power(2, LEAST(c.quiet_runs, %s)), %s)::int) "
            "   OR (c.waiting_on = 'person' AND i.state = 'open') "
            "   OR (c.waiting_on = 'outside' AND c.waiting_until > now())) AS alone "
            "FROM work_claims c LEFT JOIN inbox_items i ON i.id = c.waiting_item "
            "WHERE c.seat_id = %s AND c.case_ref = ANY(%s)",
            (backoff.minutes, _MAX_DOUBLINGS, max(backoff.max_minutes, backoff.minutes),
             uuid.UUID(seat_id), list(case_refs)))
        rows = cur.fetchall()
    return ({r["case_ref"] for r in rows if r["alone"]},
            {r["case_ref"] for r in rows if r["on_person"]})


def sweep(runtime: SeatRuntime, *, backoff_minutes: int = 60, batch: int = 100,
          backoff_max_minutes: int = 24 * 60) -> int:
    """One sweep over every subscribed pile. Returns how many wake-ups it queued."""
    backoff = Backoff(backoff_minutes, backoff_max_minutes)
    woke = 0
    for sub in _subscriptions():
        try:
            seat = runtime.adapter.principal(sub.agent_id)
            entries = _entries(sub.pile, seat, batch)
            woke += _visit(runtime, sub, entries, backoff)
        except AgentUnavailable:
            continue
        except Exception:  # noqa: BLE001 — one failing pile must not stop the others
            log.exception("pile %s failed for seat %s — skipped", sub.pile, sub.seat_id)
            continue
    return woke


def _visit(runtime: SeatRuntime, sub: _Swept, entries: list[tuple[str, datetime | date | None]],
           backoff: Backoff) -> int:
    resource = piles.resource_of(sub.pile)
    refs = {entity_id: f"{resource}:{entity_id}" for entity_id, _ in entries}
    recent, on_person = _left_alone(sub.seat_id, list(refs.values()), backoff)
    now = datetime.now(UTC)
    woke = 0
    for entity_id, since in entries:
        case_ref = refs[entity_id]
        if (sub.stuck_after_hours is not None and since is not None and case_ref not in on_person
                and business_time.as_instant(since) < now - timedelta(hours=sub.stuck_after_hours)):
            raise_stuck(sub.seat_id, sub.parent, sub.title, case_ref,
                        business_time.as_instant(since),
                        sub.stuck_after_hours, sub.tenant_id)
        if not sub.stopped and case_ref not in recent and runtime.enqueue(
                Wake(sub.seat_id, sub.agent_id, f"{SWEEP_PREFIX}{sub.pile}", case_ref, entity_id)):
            woke += 1
    return woke
