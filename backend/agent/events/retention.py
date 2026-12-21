"""Audit retention — the job that expires old audit records.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Retention") and AGENT.md §10
(audit logging).

``audit_log`` gains a row for every capability call, reads included, and is the
one store that grows without a bound unless something deletes from it. How long
records must be kept is each project's decision — often a regulator's — so the
template ships the mechanism and no period: ``AUDIT_RETENTION_DAYS`` is ``0``
(keep forever) until the project sets it from its BRD.

Run by the job runner (``agent/jobs.py``), as the system. Deletes in batches,
each its own short transaction, until a batch comes back short — a backlog is
cleared in one tick without any transaction holding more than a batch of locks.
``FOR UPDATE SKIP LOCKED`` lets every replica run it at once. Records are expired
by when the action happened (``occurred_at``), not when they were written.

``case_journal`` is not touched: a case's history is kept by design
(``EVENT-DRIVEN-WORK.md`` §4).
"""

from __future__ import annotations

from datetime import datetime

from agent.transactions import connection, transactional


def expire_audit(retention_days: int, batch: int, now: datetime | None = None) -> int:
    """Delete audit records older than ``retention_days``. Returns how many.

    ``retention_days`` of 0 or less keeps everything."""
    if retention_days <= 0:
        return 0
    total = 0
    while True:
        deleted = _expire_batch(retention_days, batch, now)
        total += deleted
        if deleted < batch:
            return total


@transactional
def _expire_batch(retention_days: int, batch: int, now: datetime | None) -> int:
    with connection().cursor() as cur:
        cur.execute(
            "DELETE FROM audit_log WHERE event_id IN ("
            "  SELECT event_id FROM audit_log "
            "  WHERE occurred_at < COALESCE(%s, now()) - make_interval(days => %s) "
            "  ORDER BY occurred_at LIMIT %s FOR UPDATE SKIP LOCKED)",
            (now, retention_days, batch),
        )
        return cur.rowcount
