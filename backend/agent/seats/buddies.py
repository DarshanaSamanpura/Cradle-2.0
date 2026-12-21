"""Buddies — every person's chat-only personal agent, kept in step by Cradle.

DERIVED FROM CRADLE-DECISIONS.md #114 (buddy by default, decided with the developer
on 2026-11-04).

* **One per person, opened by Cradle**, never on first use: an agent seat of kind
  ``buddy`` beneath the person's implicit seat (created if they have none), so it
  never moves when their positions change. ``reconcile`` opens, pauses, resumes and
  retires buddies to match ``buddy_rules`` — after a person is appointed or leaves,
  a position retires, a group's members change, a switch or budget changes, and at
  startup. Retired keeps every record; coming back reopens the same seat, memory
  and all.
* **Its rights follow its person** (``agent/authz/decisions.py``): on its own it
  holds every live capability but those withheld, usable only for its person —
  ``for_person`` intersects them with the person in the seat they act in when they
  ask, and gives back the agent's way up to its owner (asking, replying).
* **Chat-only** (B8): never scheduled, subscribed, delegated, moved or retired by
  hand — ``refuse`` says so, and says where that work goes instead.
* **Paused by the stop switch** (#91, Q3): an administrator's off stops the seat,
  marked ``stopped_by_switch``; only ``org_buddy:switch`` lifts it.

``BUDDIES=off`` opens none; those already open stay as they are.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, replace
from typing import Any

from agent.authz import Principal
from agent.authz.decisions import AGENT_INBOX
from agent.seats import buddy_rules
from agent.seats.buddy_rules import Budgets, Switch
from agent.services.errors import Refused
from agent.services.org_chart._rows import AgentSeatRows, agent_seat_rows
from agent.transactions import connection, transactional

log = logging.getLogger(__name__)

KIND = "buddy"
TEMPLATE_REF = "cradle:buddy"
STOP_REASON = "switched off by the administrator"
JOB = ("{name}'s personal assistant. Answers when {name} asks, with what {name} may do in "
       "the seat they act in at the time, and asks {name} before anything irreversible or "
       "outside the system. Chat only: it never runs schedules or works on business "
       "events — that is the work of the agent seats on the chart.")
REDIRECT = ("a buddy is its person's chat assistant: it never runs schedules or works on "
            "business events. Scheduled or event-driven work is done by an agent seat — one "
            "you manage, or ask your manager or System Administrator; the setup assistant "
            "can set one up")


@dataclass(frozen=True)
class Config:
    enabled: bool = True
    calls_per_day: int = 300
    outside_calls_per_day: int = 50


_config = Config()


def configure(config: Config) -> None:
    """Set at startup from ``BUDDIES``, ``BUDDY_CALLS_PER_DAY`` and
    ``BUDDY_OUTSIDE_CALLS_PER_DAY``."""
    global _config
    _config = config


def enabled() -> bool:
    return _config.enabled


def is_buddy(cur: Any, seat: Any) -> bool:
    cur.execute("SELECT seat_kind FROM positions WHERE id = %s", (seat,))
    row = cur.fetchone()
    return row is not None and row["seat_kind"] == KIND


def refuse(cur: Any, seat: Any, action: str) -> None:
    """Refuse ``action`` on a buddy: Cradle keeps it, and it only chats."""
    if is_buddy(cur, seat):
        raise Refused(f"cannot {action}: {REDIRECT}")


def for_person(agent: Principal, person: Principal) -> Principal:
    """The buddy acting for its person, in the seat they act in now: what both may
    do — so the seat's capabilities, columns, rows and limits, less what is
    withheld — and the way up to its owner, which every agent keeps."""
    acting = agent.for_person(person)
    held = acting.permissions
    if held is None:  # pragma: no cover — for_person always sets permissions
        return acting
    return acting.with_permissions(replace(held, capabilities=held.capabilities | AGENT_INBOX))


@dataclass
class Reconciled:
    """What one reconcile changed."""

    opened: int = 0
    reopened: int = 0
    retired: int = 0
    paused: int = 0
    resumed: int = 0


def reconcile(cur: Any, tenant: Any) -> Reconciled:
    """Bring every buddy in ``tenant`` in step with the people, switches and
    budgets — inside the caller's transaction. Running it twice changes nothing."""
    done = Reconciled()
    if not _config.enabled:
        return done
    company = "" if tenant is None else str(tenant)
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"cradle:buddies:{company}",))
    facts = _Facts.read(cur, tenant)
    for person in facts.people:
        _bring(cur, tenant, facts, person, done)
    return done


@transactional
def ensure_buddies() -> Reconciled:
    """At startup: reconcile every company. Idempotent."""
    total = Reconciled()
    if not _config.enabled:
        return total
    with connection().cursor() as cur:
        cur.execute("SELECT DISTINCT tenant_id FROM principals WHERE kind = 'human'")
        for row in cur.fetchall():
            done = reconcile(cur, row["tenant_id"])
            for field in ("opened", "reopened", "retired", "paused", "resumed"):
                setattr(total, field, getattr(total, field) + getattr(done, field))
    return total


def _bring(cur: Any, tenant: Any, facts: _Facts, person: Any, done: Reconciled) -> None:
    pid = str(person["person"])
    groups = facts.groups.get(pid, ())
    switch = buddy_rules.effective_switch(
        facts.switches.get(("person", pid)),
        [s for g in groups if (s := facts.switches.get(("group", g))) is not None])
    want = buddy_rules.wanted(person["on_chart"], switch, person["buddy"] is not None)
    if not want.live:
        if person["buddy"] is not None:
            _retire(cur, person["buddy"])
            done.retired += 1
        return
    seat = person["buddy"]
    if seat is None:
        seat, reopened = _open(cur, tenant, person)
        done.reopened += reopened
        done.opened += not reopened
    _pause(cur, seat, want.paused_by, done)
    calls = buddy_rules.calls_per_day(facts.budgets_for(pid, groups, person["on_chart"]),
                                      _config.calls_per_day if person["on_chart"]
                                      else _config.outside_calls_per_day)
    _budget(cur, seat, calls, person["person"])


def _open(cur: Any, tenant: Any, person: Any) -> tuple[uuid.UUID, bool]:
    """Reopen the person's last buddy, or open one — its seat id, and whether reopened."""
    pid = uuid.UUID(str(person["person"]))
    home = _implicit_seat(cur, pid, tenant)
    if person["retired_buddy"] is not None:
        seat = uuid.UUID(str(person["retired_buddy"]))
        cur.execute("UPDATE positions SET retired_at = NULL, reports_to = %s WHERE id = %s",
                    (home, seat))
        cur.execute("INSERT INTO position_holders (position_id, holder_id, appointed_by) "
                    "SELECT %s, id, %s FROM principals WHERE owner_id = %s AND kind = 'agent'",
                    (seat, pid, seat))
        log.info("reopened buddy %s for %s", seat, pid)
        return seat, True
    name = person["email"] or "this person"
    row = agent_seat_rows(cur, AgentSeatRows(
        tenant, pid, home, f"{name}'s assistant", description=JOB.format(name=name),
        template_ref=TEMPLATE_REF, kind=KIND, buddy_for=pid))
    seat = uuid.UUID(str(row["id"]))
    log.info("opened buddy %s for %s", seat, pid)
    return seat, False


def _implicit_seat(cur: Any, person: uuid.UUID, tenant: Any) -> uuid.UUID:
    cur.execute("SELECT id FROM positions WHERE implicit_for = %s AND retired_at IS NULL",
                (person,))
    row = cur.fetchone()
    if row is not None:
        return uuid.UUID(str(row["id"]))
    sid = uuid.uuid4()
    cur.execute("INSERT INTO principals (id, kind, tenant_id) VALUES (%s, 'position', %s)",
                (sid, tenant))
    cur.execute("INSERT INTO positions (id, title, tenant_id, created_by, implicit_for) "
                "VALUES (%s, 'Personal seat', %s, %s, %s)", (sid, tenant, person, person))
    return sid


def _retire(cur: Any, seat: Any) -> None:
    cur.execute("UPDATE position_holders SET until = now() "
                "WHERE position_id = %s AND until IS NULL", (seat,))
    cur.execute("UPDATE positions SET retired_at = now() WHERE id = %s", (seat,))
    log.info("retired buddy %s", seat)


def _pause(cur: Any, seat: Any, by: Switch | None, done: Reconciled) -> None:
    cur.execute("SELECT stopped_by_switch FROM positions WHERE id = %s", (seat,))
    row = cur.fetchone()
    switched = row is not None and row["stopped_by_switch"]
    if by is not None and not switched:
        cur.execute("UPDATE positions SET stopped_at = now(), stopped_by = %s, "
                    "stop_reason = %s, stopped_by_switch = true WHERE id = %s",
                    (uuid.UUID(by.set_by), STOP_REASON, seat))
        done.paused += 1
    elif by is None and switched:
        cur.execute("UPDATE positions SET stopped_at = NULL, stopped_by = NULL, "
                    "stop_reason = NULL, stopped_by_switch = false WHERE id = %s", (seat,))
        done.resumed += 1


def _budget(cur: Any, seat: Any, calls: int, person: Any) -> None:
    cur.execute(
        "INSERT INTO seat_budgets (seat_id, metric, period, cap, warn_at, set_by) "
        "VALUES (%s, 'calls', 'day', %s, 0.8, %s) ON CONFLICT (seat_id, metric, period) "
        "DO UPDATE SET cap = EXCLUDED.cap WHERE seat_budgets.cap <> EXCLUDED.cap",
        (seat, calls, person))


@dataclass
class _Facts:
    """Everything one reconcile reads, in five queries."""

    people: list[Any]
    groups: dict[str, tuple[str, ...]]
    switches: dict[tuple[str, str], Switch]
    budgets: dict[tuple[str, str | None, bool | None], int]

    def budgets_for(self, person: str, groups: tuple[str, ...], on_chart: bool) -> Budgets:
        return Budgets(
            own=self.budgets.get(("person", person, None)),
            groups=tuple(b for g in groups
                         if (b := self.budgets.get(("group", g, None))) is not None),
            company=self.budgets.get(("company", None, on_chart)))

    @classmethod
    def read(cls, cur: Any, tenant: Any) -> _Facts:
        return cls(_people(cur, tenant), _groups(cur, tenant), _switches(cur, tenant),
                   _budgets(cur, tenant))


def _people(cur: Any, tenant: Any) -> list[Any]:
    cur.execute(
        "SELECT pr.id AS person, u.email, "
        "  EXISTS (SELECT 1 FROM position_holders h JOIN positions p ON p.id = h.position_id "
        "    WHERE h.holder_id = pr.id AND h.until IS NULL AND p.retired_at IS NULL "
        "    AND p.seat_type = 'human' AND p.implicit_for IS NULL) AS on_chart, "
        "  b.id AS buddy, "
        "  (SELECT r.id FROM positions r WHERE r.buddy_for = pr.id AND r.retired_at IS NOT NULL "
        "    ORDER BY r.retired_at DESC LIMIT 1) AS retired_buddy "
        "FROM principals pr LEFT JOIN users u ON u.id = pr.id "
        "LEFT JOIN positions b ON b.buddy_for = pr.id AND b.retired_at IS NULL "
        "WHERE pr.kind = 'human' AND pr.tenant_id IS NOT DISTINCT FROM %s ORDER BY pr.id",
        (tenant,))
    return list(cur.fetchall())


def _groups(cur: Any, tenant: Any) -> dict[str, tuple[str, ...]]:
    """Each person's groups — their own and those of the seats they hold."""
    cur.execute(
        "SELECT DISTINCT m.person, pg.group_id FROM ("
        "  SELECT id AS person, id AS member FROM principals "
        "  WHERE kind = 'human' AND tenant_id IS NOT DISTINCT FROM %s "
        "  UNION ALL SELECT h.holder_id, h.position_id FROM position_holders h "
        "  JOIN positions p ON p.id = h.position_id WHERE h.until IS NULL "
        "  AND p.retired_at IS NULL AND p.tenant_id IS NOT DISTINCT FROM %s"
        ") m JOIN principal_groups pg ON pg.principal_id = m.member ORDER BY 1, 2",
        (tenant, tenant))
    out: dict[str, list[str]] = {}
    for row in cur.fetchall():
        out.setdefault(str(row["person"]), []).append(str(row["group_id"]))
    return {k: tuple(v) for k, v in out.items()}


def _switches(cur: Any, tenant: Any) -> dict[tuple[str, str], Switch]:
    cur.execute("SELECT scope, target_id, switched_on, set_by FROM buddy_switches "
                "WHERE tenant_id IS NOT DISTINCT FROM %s", (tenant,))
    return {(r["scope"], str(r["target_id"])): Switch(r["switched_on"], str(r["set_by"]))
            for r in cur.fetchall()}


def _budgets(cur: Any, tenant: Any) -> dict[tuple[str, str | None, bool | None], int]:
    cur.execute("SELECT scope, target_id, on_chart, calls_per_day FROM buddy_budgets "
                "WHERE tenant_id IS NOT DISTINCT FROM %s", (tenant,))
    return {(r["scope"], None if r["target_id"] is None else str(r["target_id"]),
             r["on_chart"]): int(r["calls_per_day"]) for r in cur.fetchall()}
