"""Appoint an administrator — ``make authz-grant EMAIL=... [GROUP=authz-admins]``.

DERIVED FROM docs/reference/AUTHORIZATION.md ("Bootstrapping the first
administrator").

In a fresh project nobody holds the ``authz_*`` capabilities, so the admin
endpoints are unreachable by design. This is how the first administrator comes
to exist: an operator with database access runs it, deliberately — not a config
value that silently grants the highest privilege, and not "whoever registers
first", which is a race on any exposed deployment.

It creates the group in the user's tenant if it is missing, grants it every live
``authz_*`` and ``org_*`` capability — administering access and shaping the
organization chart are both the framework's own administration, and nobody else
can create the chart's first position — every ``buddy:*`` capability (a person's own
buddy, CRADLE-DECISIONS.md #114) — and every ``inbox:*`` capability a person
uses (not the ones agents hold implicitly), since without them nobody could ever
be granted the inbox and nothing an agent sends up could be decided. Then it adds
the user. Idempotent: running it twice changes
nothing the second time. The act is written to the audit log with the operator's
OS user as the actor, since it bypasses the service layer and the event bus.

The user must already have registered; this grants, it does not create accounts.

``TENANT`` (``--tenant NAME``) makes this a tenant's first administrator: the
tenant is created if missing and the user placed in it — once, while they have
no tenant and hold nothing (``agent/authz/tenancy.py``). The group is then that
tenant's. Everyone else joins by the invitations this administrator sends.

``CAPABILITIES`` (``--capabilities``) also gives that administrator the project's
own capabilities — exact keys, ``resource:*``, or ``*`` for every one — in the
same group. The reach rule lets nobody grant what they do not hold, so without
this no domain capability could ever reach a group through the admin UI. An exact
key is granted as itself. ``*`` and ``resource:*`` are kept on the group as
**live patterns** (CRADLE-DECISIONS.md #68): they match every capability that
exists whenever permissions are computed, so one added later — by a Cradle
upgrade, the project, a rename — is held without running this again. All or
nothing: a pattern that matches no live capability fails the whole run. Revoking
stays in the admin UI (a pattern is removed there like a capability); this only
adds.

A person who holds a position acts in it, on the seat's groups alone — their own
groups, this one included, do not apply while they do (VIRTUAL-EMPLOYEES.md §2,
CRADLE-DECISIONS.md #27). The script grants all the same, and warns, naming the seats.
"""

from __future__ import annotations

import argparse
import getpass
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from agent import db, migrate
from agent.authz import registry, tenancy
from agent.authz import schema as authz_schema
from agent.authz.decisions import AGENT_INBOX
from agent.events import audit
from agent.settings import Settings

DEFAULT_GROUP = "authz-admins"


@dataclass(frozen=True)
class Granted:
    principal_id: str
    group_id: str
    group_created: bool
    capabilities_added: int
    joined: bool
    #: Domain capabilities newly added by ``patterns``, with their risk class.
    domain_added: tuple[tuple[str, str | None], ...] = field(default=())
    #: Titles of the positions the person holds — in which this group does not apply.
    seats: tuple[str, ...] = field(default=())
    #: The tenant's name and whether it was created, the user placed (``--tenant``).
    tenant: tuple[str, bool, bool] | None = None


class GrantError(Exception):
    """Something the operator has to fix, reported without a traceback."""


def _prepare(conn: db.DbConn) -> None:
    """The same schema and registry sync the backend performs at startup, so this
    works against a database the backend has never started on."""
    db.init_schema(conn)
    authz_schema.init_schema(conn)
    audit.init_schema(conn)
    migrate.apply_migrations(conn)
    registry.sync(conn)


def _group(conn: db.DbConn, name: str, tenant: uuid.UUID | None) -> tuple[uuid.UUID, bool]:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM groups WHERE name = %s AND tenant_id IS NOT DISTINCT FROM %s",
                    (name, tenant))
        row = cur.fetchone()
        if row is not None:
            return row["id"], False
        gid = uuid.uuid4()
        cur.execute(
            "INSERT INTO groups (id, name, description, tenant_id) VALUES (%s, %s, %s, %s)",
            (gid, name, "Administers the authorization framework (created by authz-grant)",
             tenant),
        )
        return gid, True


def _resolve(conn: db.DbConn, patterns: Sequence[str]) -> dict[str, str | None]:
    """Live capability keys (with risk class) matched by ``patterns``. Raises
    ``GrantError`` naming the first pattern that matches no live capability."""
    with conn.cursor() as cur:
        cur.execute("SELECT key, risk_class, retired_at IS NOT NULL AS retired "
                    "FROM system_functions ORDER BY key")
        catalog = cur.fetchall()
    found: dict[str, str | None] = {}
    for pattern in patterns:
        matched = [r for r in catalog if _matches(pattern, r["key"])]
        live = {r["key"]: r["risk_class"] for r in matched if not r["retired"]}
        if not live:
            reason = "only retired capabilities" if matched else "no capability"
            raise GrantError(f"{pattern!r} matches {reason} — nothing was granted")
        found.update(live)
    return found


def _held(cur: Any, gid: uuid.UUID) -> set[str]:
    """Every live capability the group grants — explicit grants and patterns."""
    cur.execute("SELECT f.key FROM group_grants g JOIN system_functions f ON f.id = g.function_id "
                "WHERE g.group_id = %s AND f.retired_at IS NULL", (gid,))
    return {r["key"] for r in cur.fetchall()}


def _matches(pattern: str, key: str) -> bool:
    if pattern == "*":
        return True
    if pattern.count(":") != 1:
        raise GrantError(f"{pattern!r} is not a capability pattern — use "
                         "'resource:action', 'resource:*' or '*'")
    if pattern.endswith(":*"):
        return key.startswith(pattern[:-1])
    return key == pattern


def _place(conn: db.DbConn, user_id: str, tenant_name: str) -> tuple[str, bool, bool]:
    try:
        tid, created = tenancy.ensure_tenant(conn, tenant_name)
        placed = tenancy.place(conn, user_id, tid)
    except tenancy.TenancyError as err:
        conn.rollback()
        raise GrantError(f"tenant {tenant_name!r}: {err}") from None
    return tenant_name.strip(), created, placed


def grant(conn: db.DbConn, email: str, group_name: str = DEFAULT_GROUP,
          patterns: Sequence[str] = (), tenant_name: str | None = None) -> Granted:
    """Make ``email``'s user an administrator, holding ``patterns`` too — of
    ``tenant_name`` when given. One transaction."""
    _prepare(conn)
    domain = _resolve(conn, patterns)
    user = db.get_user_by_email(conn, email)
    if user is None:
        raise GrantError(f"no user registered as {email!r} — register first, then grant")
    authz_schema.ensure_principal(conn, user.id)
    placed = _place(conn, user.id, tenant_name) if tenant_name is not None else None
    principal = authz_schema.load_principal(conn, user.id)
    assert principal is not None  # ensure_principal just guaranteed it
    tenant = None if principal.tenant_id is None else uuid.UUID(principal.tenant_id)

    gid, created = _group(conn, group_name, tenant)
    wildcards = sorted({p for p in patterns if p == "*" or p.endswith(":*")})
    exact = sorted(k for k in domain if not any(_matches(w, k) for w in wildcards))
    with conn.cursor() as cur:
        before = _held(cur, gid)
        cur.execute(
            "INSERT INTO group_functions (group_id, function_id) "
            "SELECT %s, id FROM system_functions "
            "WHERE (key LIKE 'authz\\_%%' OR key LIKE 'org\\_%%' OR key LIKE 'buddy:%%' "
            "  OR (key LIKE 'inbox:%%' AND NOT key = ANY(%s))) AND retired_at IS NULL "
            "ON CONFLICT DO NOTHING",
            (gid, sorted(AGENT_INBOX)),
        )
        with_base = _held(cur, gid)  # what the admin capabilities alone give
        cur.execute(
            "INSERT INTO group_functions (group_id, function_id) "
            "SELECT %s, id FROM system_functions WHERE key = ANY(%s) ON CONFLICT DO NOTHING",
            (gid, exact),
        )
        for wildcard in wildcards:
            cur.execute("INSERT INTO group_capability_patterns (group_id, pattern) "
                        "VALUES (%s, %s) ON CONFLICT DO NOTHING", (gid, wildcard))
        now_held = _held(cur, gid)
        new_domain = sorted(k for k in now_held - with_base if k in domain)
        added = len(now_held - before)
        cur.execute("INSERT INTO principal_groups VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (uuid.UUID(user.id), gid))
        joined = cur.rowcount == 1
        cur.execute("SELECT p.title FROM position_holders h JOIN positions p ON p.id = h.position_id "
                    "WHERE h.holder_id = %s AND h.until IS NULL AND p.retired_at IS NULL "
                    "AND p.implicit_for IS NULL ORDER BY p.title", (uuid.UUID(user.id),))
        seats = tuple(r["title"] for r in cur.fetchall())
    conn.commit()
    return Granted(user.id, str(gid), created, added, joined,
                   tuple((k, domain[k]) for k in new_domain), seats, placed)


def _audit(pool: db.DbPool, granted: Granted, group_name: str,
           patterns: Sequence[str], tenant_id: str | None = None) -> None:
    operator = f"operator:{getpass.getuser()}"
    audit.PostgresAuditSink(pool).record(audit.AuditRecord(
        event_id=str(uuid.uuid4()), event_key="authz_group.bootstrap.succeeded",
        capability="authz_group:bootstrap", outcome="succeeded",
        actor_id=operator, actor_kind="operator", acting_for=operator, tenant_id=tenant_id,
        entity_type="authz_group", entity_id=granted.group_id, source="scripts.authz_grant",
        correlation_id=None, failure=None, occurred_at=datetime.now(UTC),
        details={"principal_id": granted.principal_id, "group": group_name,
                 "capabilities_added": granted.capabilities_added,
                 "patterns": list(patterns),
                 "capabilities": [k for k, _ in granted.domain_added],
                 "tenant": None if granted.tenant is None else granted.tenant[0]},
    ))


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True)
    parser.add_argument("--group", default=DEFAULT_GROUP)
    parser.add_argument("--capabilities", action="append", default=[],
                        help="domain capabilities to add too: 'res:act', 'res:*' or '*'; "
                             "comma-separated or repeated")
    parser.add_argument("--tenant", default=None,
                        help="make this the first administrator of the tenant NAME "
                             "(created if missing)")
    args = parser.parse_args(argv)
    patterns = [p.strip() for arg in args.capabilities for p in arg.split(",") if p.strip()]

    s = settings or Settings()
    if not s.is_per_user:
        print("authz-grant: FABRIC_STRATEGY is not per-user — there are no principals to grant.",
              file=sys.stderr)
        return 2
    pool = db.create_pool(s.app_db_url, min_size=1, max_size=1)
    try:
        with pool.connection() as conn:
            granted = grant(conn, args.email, args.group, patterns, args.tenant)
            tenant_id = _tenant_id(conn, granted.principal_id)
        _audit(pool, granted, args.group, patterns, tenant_id)
    except GrantError as err:
        print(f"authz-grant: {err}", file=sys.stderr)
        return 1
    finally:
        pool.close()

    print(f"authz-grant: {args.email} is in {args.group!r} "
          f"({'created' if granted.group_created else 'existing'} group, "
          f"{granted.capabilities_added} capabilities added, "
          f"{'joined' if granted.joined else 'already a member'}).")
    _report_tenant(granted)
    _report_domain(granted)
    _warn_seats(args.email, args.group, granted)
    return 0


def _tenant_id(conn: db.DbConn, principal_id: str) -> str | None:
    principal = authz_schema.load_principal(conn, principal_id)
    return None if principal is None else principal.tenant_id


def _report_tenant(granted: Granted) -> None:
    if granted.tenant is None:
        return
    name, created, placed = granted.tenant
    print(f"authz-grant: tenant {name!r} ({'created' if created else 'existing'}); "
          f"{'placed in it' if placed else 'already in it'}. Invite the rest from the "
          "admin endpoints: POST /api/admin/invitations.")


def _warn_seats(email: str, group: str, granted: Granted) -> None:
    if not granted.seats:
        return
    print(f"authz-grant: WARNING — {email} holds {', '.join(granted.seats)}. Acting in a seat, "
          f"a person has the seat's groups only, so {group!r} does not apply while they do. "
          "Add the group to the seat (as a member) or appoint the administration to a seat "
          "of its own.", file=sys.stderr)


def _report_domain(granted: Granted) -> None:
    if not granted.domain_added:
        return
    print("authz-grant: domain capabilities added: "
          + ", ".join(k for k, _ in granted.domain_added))
    weighty = [f"{k} ({risk})" for k, risk in granted.domain_added
               if risk in ("irreversible", "external")]
    if weighty:
        print("authz-grant: of these, irreversible or external: " + ", ".join(weighty))


if __name__ == "__main__":
    sys.exit(main())
