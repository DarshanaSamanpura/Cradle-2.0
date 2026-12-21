"""The capability registry — reconciling declared capabilities into the database.

DERIVED FROM docs/reference/AUTHORIZATION.md §4 (The function registry) and §7
(The event catalog).

Three representations, one direction of travel:

    @requires in services/ and toolkits/     ← truth
              │  make register-functions
              ▼
    agent/authz/registry.json                ← committed, reviewable in a diff
              │  reconcile at startup
              ▼
    system_functions + system_events         ← derived state

``reconcile`` is pure and touches no database, mirroring
``seed_load.concepts_to_load``: given what is declared and what is stored, it
says what to insert, update and retire. That makes the part most likely to be
subtly wrong — the part that can drop a grant — testable without a container.

Two rules carry most of the weight, and both exist because the naive version
loses permission data.

**Identity is the capability key, never the Python function name.** Renaming
``list_employees`` to ``list_staff`` would otherwise read as a delete plus an
insert, and every group grant pointing at the old row would vanish on the next
startup. Keyed on ``employee:read``, the same rename is an update to the
implementation path and the grants survive untouched.

**Absent means retired, never deleted.** A capability gone from the code has its
``retired_at`` set and is denied to everyone, but its grants stay as visible,
stale configuration someone can clear deliberately. Cascading them away
automatically would make a partial deploy or a rolled-back branch
indistinguishable from an intentional removal — and one of those silently
destroys permission data.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from agent.db import DbConn
from agent.events.event import OUTCOMES, event_key

# Fields that make a stored row stale when they differ from the declaration.
# `key` is excluded because it is the identity, not an attribute of it, and the
# declaration fields below because the database does not store them.
_COMPARED = ("kind", "module", "function", "risk_class", "description")


@dataclass(frozen=True)
class CapabilityRecord:
    """One capability as declared in code.

    ``entity``, ``entity_from_result`` and ``audit_fields`` are carried in
    ``registry.json`` but not in ``system_functions``: they shape runtime
    behaviour rather than the catalog, and adding columns to an existing table
    needs the migration mechanism §3 defers. They are in the file so that what
    the audit log keeps shows up in a review diff, and so the capability detail
    endpoint can report them.
    """

    key: str
    kind: str
    module: str
    function: str
    risk_class: str | None = None
    description: str | None = None
    entity: str | None = None
    entity_from_result: str | None = None
    audit_fields: tuple[str, ...] = ()
    #: Ledger metric -> the argument an agent's call adds to it (``ledger.py``).
    ledger: dict[str, str | float] = field(default_factory=dict)
    #: False: never pre-authorizable for an agent (``capabilities.py``).
    preauthorizable: bool = True
    #: Calls a model or an outside service — runs outside a unit (``capabilities.py``).
    outside: bool = False
    #: Other cases an action touches: resource -> parameter (``journal.py``).
    related: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class StoredCapability(CapabilityRecord):
    """One capability as currently stored, including whether it is retired."""

    retired: bool = False


@dataclass(frozen=True)
class EventRecord:
    """One event type the system can emit."""

    key: str
    source_key: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class StoredEvent(EventRecord):
    retired: bool = False


@dataclass(frozen=True)
class Reconciliation:
    """What to do to bring stored state in line with what the code declares."""

    to_insert: tuple[CapabilityRecord, ...] = ()
    to_update: tuple[CapabilityRecord, ...] = ()
    to_retire: tuple[str, ...] = ()
    to_restore: tuple[CapabilityRecord, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (self.to_insert or self.to_update or self.to_retire or self.to_restore)

    def summary(self) -> str:
        return (
            f"insert={len(self.to_insert)} update={len(self.to_update)} "
            f"retire={len(self.to_retire)} restore={len(self.to_restore)}"
        )


@dataclass(frozen=True)
class EventReconciliation:
    """What to do to bring the stored event catalog in line with the code."""

    to_insert: tuple[EventRecord, ...] = ()
    to_update: tuple[EventRecord, ...] = ()
    to_retire: tuple[str, ...] = ()
    to_restore: tuple[EventRecord, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (self.to_insert or self.to_update or self.to_retire or self.to_restore)

    def summary(self) -> str:
        return (
            f"insert={len(self.to_insert)} update={len(self.to_update)} "
            f"retire={len(self.to_retire)} restore={len(self.to_restore)}"
        )


def _differs(desired: CapabilityRecord, stored: StoredCapability) -> bool:
    return any(getattr(desired, f) != getattr(stored, f) for f in _COMPARED)


def reconcile(
    desired: Sequence[CapabilityRecord], stored: Sequence[StoredCapability]
) -> Reconciliation:
    """Compare declared capabilities against stored ones. Pure.

    A capability that is retired in the database but declared again in code is
    *restored* rather than inserted — the row and every grant attached to it are
    still there, so reverting a deletion brings the permissions back with it.
    """
    by_key = {s.key: s for s in stored}
    desired_keys = {d.key for d in desired}

    insert: list[CapabilityRecord] = []
    update: list[CapabilityRecord] = []
    restore: list[CapabilityRecord] = []

    for want in desired:
        have = by_key.get(want.key)
        if have is None:
            insert.append(want)
        elif have.retired:
            restore.append(want)
        elif _differs(want, have):
            update.append(want)

    retire = tuple(
        sorted(s.key for s in stored if not s.retired and s.key not in desired_keys)
    )
    return Reconciliation(
        to_insert=tuple(insert),
        to_update=tuple(update),
        to_retire=retire,
        to_restore=tuple(restore),
    )


# ── Events ──────────────────────────────────────────────────────────


def events_for(capability: CapabilityRecord) -> list[EventRecord]:
    """The events a capability emits.

    Every capability publishes on success and on failure alike, so the catalog
    is derivable rather than hand-maintained. ``employee:read`` becomes
    ``employee.read.succeeded`` and ``employee.read.failed``.

    The catalog exists so that subscription can be authorized at all: granting
    "may subscribe to employee.read.succeeded" needs the event type to be a
    thing that can be granted, rather than an arbitrary string a subscriber
    invents.
    """
    what = capability.description or capability.key
    return [
        EventRecord(
            key=event_key(capability.key, outcome),
            source_key=capability.key,
            description=f"{what} — {outcome}",
        )
        for outcome in OUTCOMES
    ]


def derive_events(capabilities: Sequence[CapabilityRecord]) -> list[EventRecord]:
    """Every event derivable from a set of capabilities, ordered by key."""
    out: list[EventRecord] = []
    for capability in capabilities:
        out.extend(events_for(capability))
    return sorted(out, key=lambda e: e.key)


def reconcile_events(
    desired: Sequence[EventRecord], stored: Sequence[StoredEvent]
) -> EventReconciliation:
    """The same retire-and-restore semantics, for the event catalog.

    Written out rather than routed through ``reconcile``: sharing one
    implementation would mean translating events into capabilities and back,
    which hides the event's source behind a field that means something else.
    Twelve obvious lines are worth more here than one clever reuse.
    """
    by_key = {s.key: s for s in stored}
    desired_keys = {d.key for d in desired}

    insert: list[EventRecord] = []
    update: list[EventRecord] = []
    restore: list[EventRecord] = []

    for want in desired:
        have = by_key.get(want.key)
        if have is None:
            insert.append(want)
        elif have.retired:
            restore.append(want)
        elif (want.source_key, want.description) != (have.source_key, have.description):
            update.append(want)

    retire = tuple(
        sorted(s.key for s in stored if not s.retired and s.key not in desired_keys)
    )
    return EventReconciliation(
        to_insert=tuple(insert),
        to_update=tuple(update),
        to_retire=retire,
        to_restore=tuple(restore),
    )


# ── Loading and applying ────────────────────────────────────────────

REGISTRY_PATH = Path(__file__).resolve().parent / "registry.json"


class RegistryUnavailable(Exception):
    """The registry file is missing or unreadable.

    Fatal at startup rather than a warning: running against a stale or absent
    registry means capabilities the code declares are denied to everyone, which
    looks like a permissions bug and is very hard to trace back to a missing
    file.
    """


def load(path: Path | None = None) -> tuple[list[CapabilityRecord], list[EventRecord]]:
    """Read the committed registry. Raises ``RegistryUnavailable`` if it cannot."""
    target = path or REGISTRY_PATH
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as err:
        raise RegistryUnavailable(
            f"{target} is missing. Run `make register-functions` and commit the "
            "result — without it every declared capability is denied"
        ) from err
    except json.JSONDecodeError as err:
        raise RegistryUnavailable(f"{target} is not valid JSON: {err}") from err

    capabilities = [
        CapabilityRecord(**{**c, "audit_fields": tuple(c.get("audit_fields", ())),
                            "ledger": dict(c.get("ledger", {})),
                            "related": dict(c.get("related", {}))})
        for c in payload.get("capabilities", [])
    ]
    events = [EventRecord(**e) for e in payload.get("events", [])]
    return capabilities, events


def read_stored(conn: DbConn) -> list[StoredCapability]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT key, kind, module, function, risk_class, description, "
            "retired_at FROM system_functions"
        )
        return [
            StoredCapability(
                key=r["key"], kind=r["kind"], module=r["module"],
                function=r["function"], risk_class=r["risk_class"],
                description=r["description"], retired=r["retired_at"] is not None,
            )
            for r in cur.fetchall()
        ]


def read_stored_events(conn: DbConn) -> list[StoredEvent]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT e.key, f.key AS source_key, e.description, e.retired_at "
            "FROM system_events e LEFT JOIN system_functions f "
            "ON f.id = e.source_function_id"
        )
        return [
            StoredEvent(
                key=r["key"], source_key=r["source_key"],
                description=r["description"], retired=r["retired_at"] is not None,
            )
            for r in cur.fetchall()
        ]


def _upsert_capabilities(conn: DbConn, records: Sequence[CapabilityRecord]) -> None:
    """Insert, update and un-retire in one statement.

    An upsert rather than a bare INSERT because reconciliation runs on every
    boot: two replicas starting together would otherwise race, and one would
    fail on the unique key.
    """
    with conn.cursor() as cur:
        for rec in records:
            cur.execute(
                "INSERT INTO system_functions "
                "(id, key, kind, module, function, risk_class, description) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (key) DO UPDATE SET "
                "kind = EXCLUDED.kind, module = EXCLUDED.module, "
                "function = EXCLUDED.function, risk_class = EXCLUDED.risk_class, "
                "description = EXCLUDED.description, retired_at = NULL",
                (uuid.uuid4(), rec.key, rec.kind, rec.module, rec.function,
                 rec.risk_class, rec.description),
            )


def _retire(conn: DbConn, table: str, keys: Sequence[str]) -> None:
    if not keys:
        return
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {table} SET retired_at = now() "  # noqa: S608  # nosec B608 - table is a literal
            "WHERE key = ANY(%s) AND retired_at IS NULL",
            (list(keys),),
        )


def _upsert_events(conn: DbConn, records: Sequence[EventRecord]) -> None:
    with conn.cursor() as cur:
        for rec in records:
            cur.execute(
                "INSERT INTO system_events (id, key, source_function_id, description) "
                "VALUES (%s, %s, (SELECT id FROM system_functions WHERE key = %s), %s) "
                "ON CONFLICT (key) DO UPDATE SET "
                "source_function_id = EXCLUDED.source_function_id, "
                "description = EXCLUDED.description, retired_at = NULL",
                (uuid.uuid4(), rec.key, rec.source_key, rec.description),
            )


def sync(conn: DbConn, path: Path | None = None) -> tuple[Reconciliation, EventReconciliation]:
    """Bring the database in line with the committed registry.

    Called once per process from the lifespan, after the schema is applied.
    Returns both reconciliations so the caller can log what actually changed —
    a silent sync gives no way to tell a no-op from a broken one.
    """
    capabilities, events = load(path)

    plan = reconcile(capabilities, read_stored(conn))
    _upsert_capabilities(conn, (*plan.to_insert, *plan.to_update, *plan.to_restore))
    _retire(conn, "system_functions", plan.to_retire)

    event_plan = reconcile_events(events, read_stored_events(conn))
    _upsert_events(conn, (*event_plan.to_insert, *event_plan.to_update, *event_plan.to_restore))
    _retire(conn, "system_events", event_plan.to_retire)

    conn.commit()
    return plan, event_plan
