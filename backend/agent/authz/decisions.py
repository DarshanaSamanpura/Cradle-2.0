"""Resolving a principal's permissions, and the decision itself.

DERIVED FROM docs/reference/AUTHORIZATION.md §1, §2 and §6.

``resolve`` is the only part of the authorization framework that reads the
database. Everything it computes is handed to the pure functions in
``permissions.py``, so the composition rules stay testable without a container.

``resolve`` always reads the database. Callers that need it often — event
delivery, request-time resolution — go through ``cache.PermissionCache``, which
keeps results in memory and drops them the moment a trigger reports a change
(CRADLE-DECISIONS.md #5). Revocation therefore still takes effect on the next lookup,
within a notification's latency of the commit.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from agent.authz.permissions import (
    DENY_ALL,
    Budget,
    Condition,
    Permissions,
    Predicate,
    RestrictionError,
    RowFilter,
    Rule,
    combine_row_filters,
    compose_denied_columns,
    tighten,
)
from agent.authz.principal import Principal
from agent.db import DbConn, DbPool

log = logging.getLogger(__name__)


class NotPermitted(Exception):
    """This principal may not do this.

    A domain exception, never an ``HTTPException``: a capability is called from
    HTTP routes and from agent tools alike, and only the adapter knows whether
    the answer is a 403 or a tool-error shape.
    """

    def __init__(self, capability: str, principal_id: str) -> None:
        super().__init__(f"principal {principal_id} may not invoke {capability}")
        self.capability = capability
        self.principal_id = principal_id


def _resource_of(capability_key: str) -> str:
    """``employee:read`` -> ``employee``."""
    return capability_key.split(":", 1)[0]


def _grants_by_group(conn: DbConn, principal_id: str) -> dict[UUID, set[str]]:
    """Which capabilities each of the principal's groups grants.

    Retired capabilities are excluded here rather than filtered later: a retired
    capability is denied to everyone, and leaving it in would make it look
    granted to anything reading this map. ``group_grants`` includes what a
    group's live patterns match ('*', 'invoice:*' — CRADLE-DECISIONS.md #68).
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT pg.group_id, f.key FROM principal_groups pg "
            "JOIN group_grants gf ON gf.group_id = pg.group_id "
            "JOIN system_functions f ON f.id = gf.function_id "
            "WHERE pg.principal_id = %s AND f.retired_at IS NULL",
            (UUID(principal_id),),
        )
        out: dict[UUID, set[str]] = {}
        for row in cur.fetchall():
            out.setdefault(row["group_id"], set()).add(row["key"])
        return out


def _parse_predicate(raw: object, *, where: str) -> Predicate:
    """A stored predicate, or ``DENY_ALL`` if it cannot be understood.

    Failing closed: a restriction nobody can parse must show no rows rather than
    all of them. Logged at error, because a permanently-denying restriction is
    something an operator needs told about rather than left to discover.
    """
    try:
        return Predicate.from_json(raw)
    except RestrictionError:
        log.exception("unreadable row predicate on %s — denying all rows", where)
        return DENY_ALL


def _restrictions(
    conn: DbConn, group_ids: list[UUID], principal_id: str
) -> tuple[
    dict[UUID, dict[str, frozenset[str]]],
    dict[UUID, dict[str, tuple[Predicate, ...]]],
    dict[str, frozenset[str]],
    dict[str, tuple[Predicate, ...]],
]:
    """Column and row restrictions, split by group and principal scope."""
    group_columns: dict[UUID, dict[str, frozenset[str]]] = {}
    group_rows: dict[UUID, dict[str, tuple[Predicate, ...]]] = {}
    own_columns: dict[str, frozenset[str]] = {}
    own_rows: dict[str, tuple[Predicate, ...]] = {}

    with conn.cursor() as cur:
        cur.execute(
            "SELECT scope, target_id, resource, denied_columns, row_predicate "
            "FROM data_restrictions "
            "WHERE (scope = 'group' AND target_id = ANY(%s)) "
            "   OR (scope = 'principal' AND target_id = %s)",
            (group_ids, UUID(principal_id)),
        )
        for row in cur.fetchall():
            resource = row["resource"]
            raw_columns = row["denied_columns"] or []
            columns = frozenset(str(c) for c in raw_columns)
            raw_predicate = row["row_predicate"]
            predicates: tuple[Predicate, ...] = ()
            if raw_predicate is not None:
                if isinstance(raw_predicate, str):
                    raw_predicate = json.loads(raw_predicate)
                predicates = (
                    _parse_predicate(raw_predicate, where=f"{row['scope']}:{resource}"),
                )

            if row["scope"] == "group":
                # Several restrictions on one group and resource all apply, as
                # they do at principal scope. Assigning instead let whichever row
                # the database returned last replace the others — an order SQL
                # does not guarantee.
                by_resource = group_columns.setdefault(row["target_id"], {})
                by_resource[resource] = by_resource.get(resource, frozenset()) | columns
                if predicates:
                    rows_by_resource = group_rows.setdefault(row["target_id"], {})
                    rows_by_resource[resource] = (*rows_by_resource.get(resource, ()), *predicates)
            else:
                own_columns[resource] = own_columns.get(resource, frozenset()) | columns
                own_rows[resource] = (*own_rows.get(resource, ()), *predicates)

    return group_columns, group_rows, own_columns, own_rows


def resolve(conn: DbConn, principal: Principal) -> Permissions:
    """Everything this principal may do, right now.

    A caller in a seat resolves to the seat's permissions, and a Buddy to its
    owner's — see ``Principal.acts_for`` — so neither can exceed what it acts
    for, whatever its own group memberships might say. Always from the database;
    the cache sits in front.
    """
    return resolve_subject(conn, principal.acts_for)


def resolve_subject(conn: DbConn, subject: str) -> Permissions:
    """The permissions of ``subject`` — a person, or a seat of any kind.

    * a person or a human seat: its own groups and restrictions;
    * an implicit seat: its person's own groups (VIRTUAL-EMPLOYEES.md §2);
    * an agent seat: ``effective(parent seat) ∩ delegated``, recursively, with
      the seat's own principal-scope restrictions on top (§3, CRADLE-DECISIONS.md #20);
    * the Screen Assistant and a buddy: their own branches, usable only for a person;
    * a retired seat: nothing.
    """
    seat = _seat(conn, subject)
    if seat is None:
        return _resolve_own(conn, subject)
    if seat["retired_at"] is not None:
        return Permissions()
    if seat["implicit_for"] is not None:
        return _resolve_own(conn, str(seat["implicit_for"]))
    if seat["seat_type"] == "agent":
        if seat["seat_kind"] == SCREEN_ASSISTANT:
            return _resolve_screen_assistant(conn, subject)
        if seat["seat_kind"] == BUDDY:
            return _resolve_buddy(conn, subject)
        return _resolve_agent_seat(conn, subject,
                                   resolve_subject(conn, str(seat["reports_to"])))
    return _resolve_own(conn, subject)


def _seat(conn: DbConn, subject: str) -> dict[str, object] | None:
    with conn.cursor() as cur:
        cur.execute("SELECT seat_type, reports_to, implicit_for, retired_at, seat_kind "
                    "FROM positions WHERE id = %s", (UUID(subject),))
        return cur.fetchone()


#: Cradle's system agent (CRADLE-DECISIONS.md #99, #104): it holds exactly the
#: read capabilities behind the project's declared forms' tools — reviewed code,
#: not delegations, and nothing from the seat above — and only ever uses them for
#: the person asking, intersected with theirs (``Principal.for_person``).
SCREEN_ASSISTANT = "screen_assistant"


def _resolve_screen_assistant(conn: DbConn, seat: str) -> Permissions:
    from agent.authz.capabilities import declarations
    from agent.screens.forms import read_capabilities

    specs = declarations()
    reads = frozenset(k for k in read_capabilities()
                      if (s := specs.get(k)) is not None and s.risk == "read")
    _, _, own_columns, own_rows = _restrictions(conn, [], seat)
    resources = {_resource_of(key) for key in reads}
    return Permissions(
        capabilities=reads,
        denied_columns={r: c for r, c in own_columns.items() if r in resources},
        row_filters={r: RowFilter(required=p) for r, p in own_rows.items()
                     if r in resources and p},
        budgets=_budgets(conn, seat), compute_at_cap=_compute_at_cap(conn, seat),
        on_behalf_only=True)


#: A person's buddy (CRADLE-DECISIONS.md #114, ``agent/seats/buddies.py``): its rights
#: follow its person live, in the seat they act in when they ask. On its own it holds
#: every live capability but those withheld from it — by its person, or by an
#: administrator for a group of theirs or of a seat they hold — usable only for its
#: person; ``buddies.for_person`` intersects them with the person's. Nothing is
#: delegated or copied, so a promotion or a lost group shows on the next call.
BUDDY = "buddy"


def _resolve_buddy(conn: DbConn, seat: str) -> Permissions:
    with conn.cursor() as cur:
        cur.execute("SELECT key FROM system_functions WHERE retired_at IS NULL")
        live = frozenset(str(r["key"]) for r in cur.fetchall())
        cur.execute(
            "SELECT w.capability FROM buddy_withheld w, positions b WHERE b.id = %(b)s "
            "AND ((w.scope = 'person' AND w.target_id = b.buddy_for) "
            "  OR (w.scope = 'group' AND w.target_id IN (SELECT pg.group_id "
            "    FROM principal_groups pg WHERE pg.principal_id = b.buddy_for "
            "    OR pg.principal_id IN (SELECT h.position_id FROM position_holders h "
            "      JOIN positions p ON p.id = h.position_id WHERE h.holder_id = b.buddy_for "
            "      AND h.until IS NULL AND p.retired_at IS NULL))))", {"b": UUID(seat)})
        withheld = frozenset(str(r["capability"]) for r in cur.fetchall())
    capabilities = live - withheld
    _, _, own_columns, own_rows = _restrictions(conn, [], seat)
    return Permissions(
        capabilities=capabilities, denied_columns=own_columns,
        row_filters={r: RowFilter(required=p) for r, p in own_rows.items() if p},
        budgets=_budgets(conn, seat), compute_at_cap=_compute_at_cap(conn, seat),
        on_behalf_only=True)


#: What every agent holds whatever is delegated to it: the way up to its owner —
#: asking, answering, and reading what its owner said in the items its seat
#: raised (INBOX.md §4, CRADLE-DECISIONS.md #31). An agent that cannot ask guesses.
AGENT_INBOX = frozenset({"inbox:ask", "inbox:reply", "inbox:follow", "inbox:report_gap"})
#: Managing its own schedules (CRADLE-DECISIONS.md #55, #56) — only for its own seat,
#: enforced in services/org_schedules/. Inherited while ``AGENT_SCHEDULING`` is
#: on; off, a manager can still delegate them to one agent.
AGENT_SCHEDULING = frozenset({"org_schedule:create", "org_schedule:list",
                              "org_schedule:update", "org_schedule:delete"})
#: Saying a case it works on waits on someone outside (CRADLE-DECISIONS.md #69) —
#: only a case its seat holds a claim on now, enforced in services/seat_work/.
AGENT_WORK = frozenset({"seat_work:wait"})
_agent_scheduling = True


def set_agent_scheduling(enabled: bool) -> None:
    """Set at startup from ``AGENT_SCHEDULING``, before any permission is resolved."""
    global _agent_scheduling
    _agent_scheduling = enabled


def agent_always() -> frozenset[str]:
    """What every agent holds now, whatever is delegated to it."""
    always = AGENT_INBOX | AGENT_WORK
    return always | AGENT_SCHEDULING if _agent_scheduling else always


@dataclass(frozen=True)
class _Delegated:
    limits: dict[str, Condition | None]
    preauthorized: frozenset[str]
    rules: dict[str, Rule]


def _delegated(conn: DbConn, seat: str) -> _Delegated:
    """The seat's live delegations, each with its condition if it has one, which of
    them are pre-authorized, and the rule of each pre-authorized under one (#95).
    Retired capabilities are excluded."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, f.key, d.condition, d.condition_description, d.preauthorized, "
            "  d.preauthorized_when, d.preauthorized_when_description, d.preauthorized_by "
            "FROM delegations d JOIN system_functions f ON f.id = d.function_id "
            "WHERE d.seat_id = %s AND d.revoked_at IS NULL AND f.retired_at IS NULL",
            (UUID(seat),),
        )
        rows = cur.fetchall()
    return _Delegated(
        limits={row["key"]: None if row["condition"] is None
                else Condition(row["condition"], row["condition_description"]) for row in rows},
        preauthorized=frozenset(row["key"] for row in rows if row["preauthorized"]),
        rules={row["key"]: Rule(str(row["id"]),
                                Condition(row["preauthorized_when"],
                                          row["preauthorized_when_description"]),
                                None if row["preauthorized_by"] is None
                                else str(row["preauthorized_by"]))
               for row in rows if row["preauthorized"] and row["preauthorized_when"]},
    )


def _preauthorizable(keys: frozenset[str]) -> frozenset[str]:
    """Drop what may never be pre-authorized, whatever a delegation row says — a
    row marked before its capability was declared so still asks a person."""
    from agent.authz.capabilities import declarations

    specs = declarations()
    return frozenset(k for k in keys if (s := specs.get(k)) is None or s.preauthorizable)


def _resolve_agent_seat(conn: DbConn, seat: str, parent: Permissions) -> Permissions:
    """``parent ∩ delegated``. Delegation only narrows: a capability the parent
    lost is gone here on the next call, whatever the delegation still says, and
    the parent's column and row restrictions carry through to the agent, as do
    its conditions — a limit set higher up the chain still binds here."""
    rows = _delegated(conn, seat)
    capabilities = parent.capabilities & frozenset(rows.limits)
    preauthorized = _preauthorizable(rows.preauthorized & capabilities)
    conditions: dict[str, tuple[Condition, ...]] = {}
    for key in capabilities:
        limit = rows.limits[key]
        conditions[key] = (*parent.conditions_for(key), *(() if limit is None else (limit,)))
    _, _, own_columns, own_rows = _restrictions(conn, [], seat)
    denied: dict[str, frozenset[str]] = {}
    filters: dict[str, RowFilter] = {}
    for resource in {_resource_of(key) for key in capabilities}:
        columns = tighten(parent.denied_for(resource), own_columns.get(resource, frozenset()))
        if columns:
            denied[resource] = columns
        inherited = parent.filter_for(resource)
        own = own_rows.get(resource, ())
        if inherited is not None or own:
            filters[resource] = RowFilter(
                alternatives=() if inherited is None else inherited.alternatives,
                required=(*(() if inherited is None else inherited.required), *own),
            )
    return Permissions(capabilities=capabilities | agent_always(), denied_columns=denied,
                       row_filters=filters, conditions={k: v for k, v in conditions.items() if v},
                       preauthorized=preauthorized,
                       rules={k: r for k, r in rows.rules.items() if k in preauthorized},
                       budgets=_budgets(conn, seat), compute_at_cap=_compute_at_cap(conn, seat))


def _compute_at_cap(conn: DbConn, seat: str) -> str | None:
    with conn.cursor() as cur:
        cur.execute("SELECT compute_at_cap FROM positions WHERE id = %s", (UUID(seat),))
        row = cur.fetchone()
    return None if row is None else row["compute_at_cap"]


def _budgets(conn: DbConn, seat: str) -> tuple[Budget, ...]:
    with conn.cursor() as cur:
        cur.execute("SELECT metric, period, cap, warn_at FROM seat_budgets WHERE seat_id = %s "
                    "ORDER BY metric, period", (UUID(seat),))
        return tuple(Budget(r["metric"], r["period"], float(r["cap"]), float(r["warn_at"]))
                     for r in cur.fetchall())


def _resolve_own(conn: DbConn, subject: str) -> Permissions:
    """A principal's own groups and principal-scope restrictions — a person, or a
    human seat."""
    grants = _grants_by_group(conn, subject)
    capabilities: frozenset[str] = (
        frozenset().union(*grants.values()) if grants else frozenset()
    )

    group_columns, group_rows, own_columns, own_rows = _restrictions(
        conn, list(grants), subject
    )

    denied: dict[str, frozenset[str]] = {}
    filters: dict[str, RowFilter] = {}

    resources = {_resource_of(key) for key in capabilities} | set(own_columns) | set(own_rows)
    for resource in resources:
        granting = [
            gid for gid, keys in grants.items()
            if any(_resource_of(k) == resource for k in keys)
        ]
        columns = tighten(
            compose_denied_columns(
                [group_columns.get(gid, {}).get(resource, frozenset()) for gid in granting]
            ),
            own_columns.get(resource, frozenset()),
        )
        if columns:
            denied[resource] = columns

        row_filter = combine_row_filters(
            [group_rows.get(gid, {}).get(resource, ()) for gid in granting],
            own_rows.get(resource, ()),
        )
        if row_filter is not None:
            filters[resource] = row_filter

    return Permissions(
        capabilities=capabilities, denied_columns=denied, row_filters=filters
    )


def authorize(principal: Principal, capability: str) -> None:
    """Raise ``NotPermitted`` unless this principal holds ``capability``.

    Denies when permissions were never resolved, rather than resolving them
    here. The decision must not perform I/O — a capability is called from a
    request that already holds a connection, and silently opening another would
    hide both the cost and the fact that nobody resolved a principal.
    """
    permissions = principal.permissions
    if permissions is None or not permissions.allows(capability):
        raise NotPermitted(capability, principal.id)
    if permissions.on_behalf_only and getattr(principal, "on_behalf_of", None) is None:
        raise NotPermitted(capability, principal.id)  # only ever for a person (#104)


def pool_resolver(pool: DbPool) -> Callable[[Principal], Permissions]:
    """``resolve`` over a pool, for callers without a connection of their own.

    The event bus uses it to read each subscriber's *current* permissions at
    every delivery. One connection per resolution, returned at once — delivery
    runs on the bus's threads, never inside a request's transaction.
    """

    def resolver(principal: Principal) -> Permissions:
        with pool.connection() as conn:
            return resolve(conn, principal)

    return resolver


def pool_principal_loader(pool: DbPool) -> Callable[[str], Principal | None]:
    """``schema.load_principal`` over a pool — the cache's principal-row loader."""
    from agent.authz.schema import load_principal

    def loader(principal_id: str) -> Principal | None:
        with pool.connection() as conn:
            return load_principal(conn, principal_id)

    return loader


def pool_holdings_loader(pool: DbPool) -> Callable[[str], frozenset[str]]:
    """``schema.load_holdings`` over a pool — the cache's seat loader."""
    from agent.authz.schema import load_holdings

    def loader(holder_id: str) -> frozenset[str]:
        with pool.connection() as conn:
            return load_holdings(conn, holder_id)

    return loader
