"""Writing items, proposals and messages — private to the inbox services.

The capability checks live in the callers. These write rows in the caller's
transaction, so an item, its first proposal and its first message appear
together or not at all.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from psycopg.types.json import Jsonb

from agent.authz import Principal
from agent.services.errors import Conflict, NotFound


class _NotJson(Exception):
    pass


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_plain(v) for v in value]
    raise _NotJson(type(value).__name__)


def as_json(value: Any) -> tuple[Any, bool]:
    """``value`` as plain JSON, and whether that was exact. Anything that is not
    becomes its text — kept for people to read, never executed."""
    try:
        return _plain(value), True
    except _NotJson:
        return json.loads(json.dumps(value, default=str)), False


@dataclass(frozen=True)
class Proposal:
    capability: str
    arguments: Mapping[str, Any]
    proposed_by: str
    reasons: str | None = None


@dataclass(frozen=True)
class NewItem:
    kind: str
    addressed_to: uuid.UUID
    title: str
    tenant_id: str | None
    deadline_hours: int
    raised_by_seat: uuid.UUID | None = None
    raised_by: str | None = None
    case_ref: str | None = None
    correlation_id: str | None = None
    dedupe_key: str | None = None
    topic: str | None = None  # a gap's declared topic (CRADLE-DECISIONS.md #88)


def dedupe_key(seat: str, capability: str, arguments: Any) -> str:
    raw = json.dumps([seat, capability, arguments], sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def open_item(cur: Any, item: NewItem, proposal: Proposal | None, opening: str,
              ) -> tuple[uuid.UUID, bool]:
    """Create the item — or find the open one with the same ``dedupe_key`` — and
    its first proposal and system message. Returns the id and whether it is new."""
    cur.execute(
        "INSERT INTO inbox_items (tenant_id, kind, addressed_to, raised_by_seat, raised_by, "
        "title, case_ref, correlation_id, dedupe_key, topic, deadline) VALUES "
        "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now() + make_interval(hours => %s)) "
        "ON CONFLICT (dedupe_key) WHERE state = 'open' AND dedupe_key IS NOT NULL DO NOTHING "
        "RETURNING id",
        (None if item.tenant_id is None else uuid.UUID(item.tenant_id), item.kind,
         item.addressed_to, item.raised_by_seat,
         None if item.raised_by is None else uuid.UUID(item.raised_by), item.title.strip(),
         item.case_ref, item.correlation_id, item.dedupe_key, item.topic,
         item.deadline_hours),
    )
    row = cur.fetchone()
    if row is None:
        cur.execute("SELECT id FROM inbox_items WHERE dedupe_key = %s AND state = 'open'",
                    (item.dedupe_key,))
        existing = cur.fetchone()
        assert existing is not None  # nosec B101 — the conflict that skipped the insert
        return uuid.UUID(str(existing["id"])), False
    item_id = uuid.UUID(str(row["id"]))
    if proposal is not None:
        add_proposal(cur, item_id, proposal)
    add_message(cur, item_id, "system", None, opening)
    return item_id, True


def add_proposal(cur: Any, item_id: uuid.UUID, proposal: Proposal) -> int:
    """The next version of the item's proposal. Earlier versions are never changed."""
    arguments, exact = as_json(dict(proposal.arguments))
    cur.execute(
        "INSERT INTO inbox_proposals (item_id, version, capability, arguments, executable, "
        "reasons, proposed_by) SELECT %s, COALESCE(MAX(version), 0) + 1, %s, %s, %s, %s, %s "
        "FROM inbox_proposals WHERE item_id = %s RETURNING version",
        (item_id, proposal.capability, Jsonb(arguments), exact, proposal.reasons,
         uuid.UUID(proposal.proposed_by), item_id),
    )
    row = cur.fetchone()
    assert row is not None  # nosec B101 — INSERT ... RETURNING always returns
    return int(row["version"])


def add_message(cur: Any, item_id: uuid.UUID, author_kind: str, author: str | None,
                body: str, version_seen: int | None = None) -> int:
    cur.execute(
        "INSERT INTO inbox_messages (item_id, seq, author_kind, author_id, body, version_seen) "
        "SELECT %s, COALESCE(MAX(seq), 0) + 1, %s, %s, %s, %s FROM inbox_messages "
        "WHERE item_id = %s RETURNING seq",
        (item_id, author_kind, None if author is None else uuid.UUID(author), body,
         version_seen, item_id),
    )
    row = cur.fetchone()
    assert row is not None  # nosec B101 — INSERT ... RETURNING always returns
    return int(row["seq"])


def current_proposal(cur: Any, item_id: uuid.UUID) -> Any:
    cur.execute("SELECT version, capability, arguments, executable FROM inbox_proposals "
                "WHERE item_id = %s ORDER BY version DESC LIMIT 1", (item_id,))
    return cur.fetchone()


def my_seat(cur: Any, principal: Principal) -> uuid.UUID | None:
    """The seat whose items the caller sees: the one they act in, or — holding
    none — their implicit seat, where their own agents' items arrive."""
    if principal.seat_id is not None:
        return uuid.UUID(principal.seat_id)
    cur.execute("SELECT id FROM positions WHERE implicit_for = %s AND retired_at IS NULL",
                (uuid.UUID(principal.id),))
    row = cur.fetchone()
    return None if row is None else uuid.UUID(str(row["id"]))


def covered_seats(cur: Any, principal: Principal) -> list[uuid.UUID]:
    """The seats whose items the caller sees: their own, and every vacant human seat
    beneath it with no occupied seat in between — a vacant seat's items show at
    the nearest occupied seat above (INBOX.md §7). Resolved on every read, so
    nothing is moved when someone leaves and nothing needs moving back.

    And always their own implicit seat, whichever seat they act in: their buddy
    sits beneath it, and what it asks or sends up is theirs to answer in any role
    (CRADLE-DECISIONS.md #114).

    The seat they act in comes first: ``item_for_me`` reads it as theirs."""
    seat = my_seat(cur, principal)
    if seat is None:
        return []
    cur.execute(
        "WITH RECURSIVE covered(id) AS (SELECT %s::uuid UNION "
        "  SELECT p.id FROM positions p JOIN covered c ON p.reports_to = c.id "
        "  WHERE p.seat_type = 'human' AND p.retired_at IS NULL AND p.implicit_for IS NULL "
        "  AND NOT EXISTS (SELECT 1 FROM position_holders h "
        "                  WHERE h.position_id = p.id AND h.until IS NULL)) "
        "SELECT id FROM covered", (seat,))
    below = [uuid.UUID(str(r["id"])) for r in cur.fetchall() if str(r["id"]) != str(seat)]
    cur.execute("SELECT id FROM positions WHERE implicit_for = %s AND retired_at IS NULL",
                (uuid.UUID(principal.id),))
    own = [uuid.UUID(str(r["id"])) for r in cur.fetchall() if str(r["id"]) != str(seat)]
    return [seat, *below, *own]


def item_for_me(cur: Any, principal: Principal, item_id: str, *, lock: bool = False) -> Any:
    """An item addressed to a seat the caller covers. Anyone else's is not found."""
    try:
        iid = uuid.UUID(item_id)
    except ValueError:
        raise NotFound("item", item_id) from None
    seats = covered_seats(cur, principal)
    cur.execute("SELECT * FROM inbox_items WHERE id = %s AND addressed_to = ANY(%s)"
                + (" FOR UPDATE" if lock else ""), (iid, seats))  # nosec B608
    row = cur.fetchone()
    if row is None:
        if seats and _moved_above(cur, iid, seats[0]):
            raise Conflict("this item has moved to the seat above — it is no longer yours "
                           "to decide")
        raise NotFound("item", item_id)
    return row


def _moved_above(cur: Any, item: uuid.UUID, seat: uuid.UUID) -> bool:
    """The item was raised beneath ``seat`` and now sits above it: it was this
    person's once, and saying where it went discloses nothing they did not see.
    Any other item stays plainly not found."""
    cur.execute(
        "WITH RECURSIVE up(id) AS (SELECT reports_to FROM positions WHERE id = %s "
        "  UNION SELECT p.reports_to FROM positions p JOIN up ON p.id = up.id), "
        "down(id) AS (SELECT id FROM positions WHERE reports_to = %s "
        "  UNION SELECT p.id FROM positions p JOIN down ON p.reports_to = down.id) "
        "SELECT 1 FROM inbox_items i WHERE i.id = %s "
        "AND i.addressed_to IN (SELECT id FROM up) AND i.raised_by_seat IN (SELECT id FROM down)",
        (seat, seat, item))
    return cur.fetchone() is not None
