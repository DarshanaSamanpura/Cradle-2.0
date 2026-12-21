"""The Screen Assistant — Cradle's one system agent, one per company.

DERIVED FROM CRADLE-DECISIONS.md #98, #99 (screen awareness, decided with the
developer on 2026-10-19). Every company has a System Administrator, marked on
its chart (#98); beneath it Cradle opens one agent seat of kind
``screen_assistant``, behind the Assistant panel every person may use
(``org_screen_assistant:ask``). It fills the form a person has open when they ask,
and helps them do things in this system; it only reads.

* **Opened by Cradle**, never on first use: at startup for every company with a
  marked System Administrator and none yet, and when an import or a moved mark
  gives a company one. Its creator is the System Administrator's position, its
  ``template_ref`` ``cradle:screen_assistant``, its budget
  ``SCREEN_ASSISTANT_CALLS_PER_DAY`` calls a day. It moves with the mark.
* **Read only and never woken.** It resolves to read capabilities only and none
  of what every other agent holds (asking its owner, schedules); a manager cannot
  delegate it more, subscribe it to events or schedule it, and it is not retired.
* **Existing companies** are marked from the template their chart came from,
  where the mark is missing.
* **Its tools are its forms', for the person asking** (#104): it holds exactly the
  read capabilities behind the declared forms' tools — reviewed code, nothing
  delegated and nothing from the System Administrator's seat — and uses them only
  for the person asking, intersected with what that person may see
  (``Principal.for_person``); the gate refuses it otherwise. A Colombo advisor gets
  Colombo's rows; the audit names them.

``SCREEN_ASSISTANT=off`` opens none and turns the panel away.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

from agent.org_templates import load_templates
from agent.services.errors import Refused
from agent.services.org_chart._rows import AgentSeatRows, agent_seat_rows
from agent.transactions import connection, transactional

log = logging.getLogger(__name__)

KIND = "screen_assistant"
TITLE = "Screen Assistant"
TEMPLATE_REF = "cradle:screen_assistant"
JOB = ("Helps every person in the company on the screen they are on: fills the form they "
       "have open when they ask, from its reference lists and what they say, and answers how "
       "to do things in this system — where to go, and who can do what. It only reads; the "
       "person checks the form and submits it. It never acts, raises requests, subscribes "
       "to events or runs schedules.")


@dataclass(frozen=True)
class Config:
    enabled: bool = True
    calls_per_day: int = 2000


_config = Config()


def configure(config: Config) -> None:
    """Set at startup from ``SCREEN_ASSISTANT`` and ``SCREEN_ASSISTANT_CALLS_PER_DAY``."""
    global _config
    _config = config


def enabled() -> bool:
    return _config.enabled


def is_screen_assistant(cur: Any, seat: Any) -> bool:
    cur.execute("SELECT seat_kind FROM positions WHERE id = %s", (seat,))
    row = cur.fetchone()
    return row is not None and row["seat_kind"] == KIND


def refuse(cur: Any, seat: Any, action: str) -> None:
    """Refuse ``action`` on the Screen Assistant: it only reads what its declared
    forms read, for the person asking, and nothing but a person asking wakes it."""
    if is_screen_assistant(cur, seat):
        raise Refused(f"cannot {action}: the Screen Assistant only reads what its declared "
                      "forms read, for the person asking, and only a person asking wakes it")


def open_beneath(cur: Any, administrator: uuid.UUID, tenant: Any) -> str | None:
    """Open the company's Screen Assistant beneath its System Administrator, or move
    it there — its seat id; None when turned off."""
    if not _config.enabled:
        return None
    cur.execute("SELECT id FROM positions WHERE seat_kind = %s AND retired_at IS NULL "
                "AND tenant_id IS NOT DISTINCT FROM %s", (KIND, tenant))
    row = cur.fetchone()
    if row is not None:
        cur.execute("UPDATE positions SET reports_to = %s WHERE id = %s",
                    (administrator, row["id"]))
        return str(row["id"])
    seat = agent_seat_rows(cur, AgentSeatRows(
        tenant, administrator, administrator, TITLE,
        description=JOB, template_ref=TEMPLATE_REF, layer="system", kind=KIND))
    cur.execute(
        "INSERT INTO seat_budgets (seat_id, metric, period, cap, warn_at, set_by) "
        "VALUES (%s, 'calls', 'day', %s, 0.8, %s)",
        (uuid.UUID(str(seat["id"])), _config.calls_per_day, administrator))
    log.info("opened the Screen Assistant %s beneath %s", seat["id"], administrator)
    return seat["id"]


@transactional
def ensure_screen_assistants() -> int:
    """At startup: mark each company's System Administrator from its chart's
    template where it is missing, then open a Screen Assistant beneath each one
    that has none. How many were opened; idempotent."""
    if not _config.enabled:
        return 0
    with connection().cursor() as cur:
        _mark_from_templates(cur)
        cur.execute(
            "SELECT a.id, a.tenant_id FROM positions a WHERE a.system_administrator "
            "AND a.retired_at IS NULL AND NOT EXISTS (SELECT 1 FROM positions s "
            "WHERE s.seat_kind = %s AND s.retired_at IS NULL "
            "AND s.tenant_id IS NOT DISTINCT FROM a.tenant_id)", (KIND,))
        missing = cur.fetchall()
        for row in missing:
            open_beneath(cur, uuid.UUID(str(row["id"])), row["tenant_id"])
    return len(missing)


def _mark_from_templates(cur: Any) -> None:
    """A company imported before the mark existed gets it on the position its
    template marks today — the earliest such position, once."""
    marked = {t.key: t.system_administrator.key for t in load_templates().values()}
    cur.execute(
        "SELECT p.id, p.tenant_id, p.template_ref FROM positions p "
        "WHERE p.template_ref IS NOT NULL AND p.retired_at IS NULL AND p.seat_type = 'human' "
        "AND p.implicit_for IS NULL AND NOT EXISTS (SELECT 1 FROM positions m "
        "WHERE m.system_administrator AND m.tenant_id IS NOT DISTINCT FROM p.tenant_id) "
        "ORDER BY p.created_at, p.id")
    done: set[str] = set()
    for row in cur.fetchall():
        company = str(row["tenant_id"])
        key, _, position = str(row["template_ref"]).partition(":")
        if company in done or marked.get(key.split("@")[0]) != position:
            continue
        cur.execute("UPDATE positions SET system_administrator = true WHERE id = %s",
                    (row["id"],))
        done.add(company)
        log.info("marked position %s System Administrator from its template", row["id"])
