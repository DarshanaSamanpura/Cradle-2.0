"""The audit trail — a subscriber, a transformer, and a sink.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("The audit sink is pluggable",
"The audit transformer") and AGENT.md §10 (audit logging).

Audit is not a separate mechanism: it subscribes to the bus like any other
consumer, as a declared system owner, so it receives every event unfiltered.

    bus ──▶ AuditTransformer ──▶ AuditSink (PostgreSQL by default)

**The transformer keeps by allow-list, never by deny-list.** An event body is a
capability's whole return value; the audit record keeps the header, the entity
reference, a row count for list results, and only the body fields a capability
declared with ``@requires(..., audit_fields=(...))``. A deny-list would let a
column added to a return value next year land in an append-only table without
anyone having decided it should — and an append-only table is the worst place to
find that out, since an erasure request then collides with a store designed
never to change.

Properties the default sink holds, and any replacement must too:

* **Idempotent.** Every bus delivers at least once, so the same event can
  arrive twice. The event id is the primary key and a duplicate is a no-op.
* **Append-only.** A trigger rejects ``UPDATE`` — an audit record that can be
  edited is not evidence. ``DELETE`` stays possible because retention has to be
  able to expire rows; *when* it does is a project decision for §10.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from psycopg.types.json import Jsonb

from agent.db import DbConn, DbPool
from agent.events.event import Event, Subscriber

log = logging.getLogger(__name__)

_SCHEMA = """
-- Replicas starting together would otherwise race on CREATE OR REPLACE, which
-- PostgreSQL can refuse with "tuple concurrently updated". Held until commit.
SELECT pg_advisory_xact_lock(hashtext('cradle_audit_schema'));
CREATE TABLE IF NOT EXISTS audit_log (
    event_id UUID PRIMARY KEY,
    event_key TEXT NOT NULL,
    capability TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('succeeded', 'failed')),
    actor_id TEXT NOT NULL,
    actor_kind TEXT NOT NULL,
    acting_for TEXT NOT NULL,
    tenant_id TEXT,
    entity_type TEXT NOT NULL,
    entity_id TEXT,
    source TEXT NOT NULL,
    correlation_id TEXT,
    failure TEXT,
    result_count INTEGER,
    details JSONB,
    occurred_at TIMESTAMPTZ NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS audit_log_entity_idx
    ON audit_log (entity_type, entity_id, occurred_at);
CREATE INDEX IF NOT EXISTS audit_log_actor_idx
    ON audit_log (acting_for, occurred_at);
CREATE INDEX IF NOT EXISTS audit_log_correlation_idx
    ON audit_log (correlation_id);

CREATE OR REPLACE FUNCTION audit_log_reject_update() RETURNS trigger
    LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END
$$;

CREATE OR REPLACE TRIGGER audit_log_append_only
    BEFORE UPDATE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_reject_update();
"""


def init_schema(conn: DbConn) -> None:
    """Create the audit table if absent. Idempotent; applied once at startup.

    Identifiers are ``TEXT`` rather than ``UUID`` on purpose: the audit trail
    must accept whatever actually called, including a malformed principal —
    that call is precisely the one worth keeping.
    """
    with conn.cursor() as cur:
        cur.execute(_SCHEMA)
    conn.commit()


@dataclass(frozen=True)
class AuditRecord:
    """What the audit trail keeps about one event — decided by the transformer."""

    event_id: str
    event_key: str
    capability: str
    outcome: str
    actor_id: str
    actor_kind: str
    acting_for: str
    tenant_id: str | None
    entity_type: str
    entity_id: str | None
    source: str
    correlation_id: str | None
    failure: str | None
    occurred_at: datetime
    result_count: int | None = None
    details: Mapping[str, Any] | None = None
    #: The person an agent acted for (CRADLE-DECISIONS.md #104).
    on_behalf_of: str | None = None


#: The body fields a capability declared for audit, looked up by capability key.
AuditFields = Callable[[str], Iterable[str]]


class AuditTransformer:
    """Event → ``AuditRecord``, keeping body fields by allow-list only."""

    def __init__(self, fields_for: AuditFields | None = None) -> None:
        self._fields_for = fields_for or (lambda _capability: ())

    def __call__(self, event: Event) -> AuditRecord:
        header, body = event.header, event.body
        details: dict[str, Any] | None = None
        if isinstance(body, Mapping):
            kept = {f: body[f] for f in self._fields_for(header.capability) if f in body}
            details = kept or None
        return AuditRecord(
            event_id=header.id, event_key=header.type, capability=header.capability,
            outcome=header.outcome, actor_id=header.actor.id, actor_kind=header.actor.kind,
            acting_for=header.actor.acting_for, tenant_id=header.tenant_id,
            entity_type=header.entity.type, entity_id=header.entity.id,
            source=header.source, correlation_id=header.correlation_id,
            failure=header.failure, occurred_at=header.occurred_at,
            result_count=len(body) if isinstance(body, list) else None,
            details=details, on_behalf_of=header.actor.on_behalf_of,
        )


class AuditSink(Protocol):
    """Where audit records go. Must be idempotent on ``event_id``."""

    def record(self, record: AuditRecord) -> None: ...


class PostgresAuditSink:
    """The default sink: one append-only row per event, in the app database."""

    def __init__(self, pool: DbPool) -> None:
        self._pool = pool

    def record(self, record: AuditRecord) -> None:
        """Persist ``record``. Raises on database failure so the bus redelivers."""
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO audit_log (event_id, event_key, capability, outcome, "
                    "actor_id, actor_kind, acting_for, tenant_id, entity_type, entity_id, "
                    "source, correlation_id, failure, result_count, details, occurred_at, "
                    "on_behalf_of) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                    "%s) "
                    "ON CONFLICT (event_id) DO NOTHING",
                    (
                        uuid.UUID(record.event_id), record.event_key, record.capability,
                        record.outcome, record.actor_id, record.actor_kind, record.acting_for,
                        record.tenant_id, record.entity_type, record.entity_id, record.source,
                        record.correlation_id, record.failure, record.result_count,
                        None if record.details is None else Jsonb(dict(record.details)),
                        record.occurred_at, record.on_behalf_of,
                    ),
                )
            conn.commit()


def audit_subscriber(sink: AuditSink, transformer: AuditTransformer) -> Subscriber:
    """The bus handler: transform, then persist."""

    def handle(event: Event) -> None:
        sink.record(transformer(event))

    return handle


def make_audit_sink(kind: str, pool: DbPool | None) -> AuditSink | None:
    """The sink ``AUDIT_SINK`` selects, or None when there is nothing to write to.

    Single-fabric mode opens no database, so it has no PostgreSQL sink — said at
    startup rather than discovered later as an empty table.
    """
    if kind == "none":
        log.warning("AUDIT_SINK=none — capability calls are not being audited")
        return None
    if kind != "postgres":
        raise ValueError(f"unknown AUDIT_SINK {kind!r}; expected 'postgres' or 'none'")
    if pool is None:
        log.info("audit sink disabled — no app database in single-fabric mode")
        return None
    return PostgresAuditSink(pool)
