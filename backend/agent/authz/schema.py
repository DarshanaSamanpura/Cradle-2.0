"""Authorization schema — principals, groups, capabilities, restrictions.

DERIVED FROM docs/reference/AUTHORIZATION.md §3 (Data model).

Kept out of ``agent/db.py`` deliberately: that module is the app database's
users and sessions, and folding seven more tables into it would push it past the
size thresholds in ``backend/CLAUDE.md`` while mixing two concerns. The lifespan
in ``agent/server.py`` applies both.

**This DDL is the frozen baseline.** Everything here was *new* when it shipped,
so ``CREATE TABLE IF NOT EXISTS`` creates it correctly on an existing deployment
as well as a fresh one. What that idiom cannot do is *evolve* a table — a column
added here later is silently skipped where the table already exists. So these
statements are never edited to change a table; every change since is a numbered
migration in ``agent/migrations/``, applied after this by ``agent/migrate.py``
(``CRADLE-DECISIONS.md`` #26). The ``CREATE OR REPLACE`` functions below are the
exception that proves the rule: they are re-applied on every start, so they are
edited here — a migration redefining one would be overwritten at the next start.

**How principals relate to users.** ``principals`` is the identity an
authorization decision is made about; ``users`` stays exactly as it was, holding
the credentials of a human principal. They share an id rather than being joined
by a foreign key, because adding one to ``users`` would mean altering it, which
is the migration problem above. Instead ``ensure_principal`` is called at
registration and again at login, so an existing deployment's users acquire their
principal rows the next time they sign in rather than needing a backfill.
"""

from __future__ import annotations

import uuid

from agent.authz.principal import Principal
from agent.db import DbConn

_SCHEMA = """
-- Replicas starting together would otherwise race on CREATE OR REPLACE, which
-- PostgreSQL can refuse with "tuple concurrently updated". Held until commit.
SELECT pg_advisory_xact_lock(hashtext('cradle_authz_schema'));
CREATE TABLE IF NOT EXISTS principals (
    id UUID PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('human', 'agent')),
    owner_id UUID REFERENCES principals(id),
    tenant_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT principal_human_has_no_owner
        CHECK (kind <> 'human' OR owner_id IS NULL),
    CONSTRAINT principal_not_self_owned
        CHECK (owner_id IS NULL OR owner_id <> id)
);

CREATE TABLE IF NOT EXISTS system_functions (
    id UUID PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL DEFAULT 'service' CHECK (kind IN ('service', 'tool')),
    module TEXT NOT NULL,
    function TEXT NOT NULL,
    risk_class TEXT CHECK (risk_class IN ('read', 'write', 'irreversible', 'external')),
    description TEXT,
    retired_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS system_events (
    id UUID PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    source_function_id UUID REFERENCES system_functions(id),
    description TEXT,
    retired_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS groups (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    tenant_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT group_name_unique_per_tenant
        UNIQUE NULLS NOT DISTINCT (tenant_id, name)
);

CREATE TABLE IF NOT EXISTS group_functions (
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    function_id UUID NOT NULL REFERENCES system_functions(id),
    PRIMARY KEY (group_id, function_id)
);

CREATE TABLE IF NOT EXISTS principal_groups (
    principal_id UUID NOT NULL REFERENCES principals(id) ON DELETE CASCADE,
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    PRIMARY KEY (principal_id, group_id)
);

CREATE TABLE IF NOT EXISTS data_restrictions (
    id UUID PRIMARY KEY,
    scope TEXT NOT NULL CHECK (scope IN ('group', 'principal')),
    target_id UUID NOT NULL,
    resource TEXT NOT NULL,
    denied_columns JSONB NOT NULL DEFAULT '[]'::jsonb,
    row_predicate JSONB,
    tenant_id UUID,
    CONSTRAINT denied_columns_is_array
        CHECK (jsonb_typeof(denied_columns) = 'array'),
    CONSTRAINT row_predicate_has_required_keys
        CHECK (
            row_predicate IS NULL
            OR (
                jsonb_typeof(row_predicate) = 'object'
                AND jsonb_exists(row_predicate, 'field')
                AND jsonb_exists(row_predicate, 'op')
                AND jsonb_exists(row_predicate, 'value')
            )
        )
);

CREATE INDEX IF NOT EXISTS principal_groups_principal_idx
    ON principal_groups (principal_id);
CREATE INDEX IF NOT EXISTS group_functions_group_idx
    ON group_functions (group_id);
CREATE INDEX IF NOT EXISTS data_restrictions_target_idx
    ON data_restrictions (scope, target_id, resource);

-- Invalidation for the in-memory permission cache (agent/authz/cache.py).
-- Triggers rather than application code, so every writer invalidates —
-- hand-typed SQL included. pg_notify is delivered only on commit and dropped on
-- rollback, and identical messages within one transaction are collapsed.
-- Payloads: 'principal:<id>' when one principal is affected, '*' otherwise.

-- A principal's permissions changed, and so did those of every seat that
-- borrows from it: the agent seats beneath a seat (effective(parent) ∩
-- delegated) and a person's implicit seat (their own groups). Notifying only
-- the principal itself would leave an agent holding a capability its parent
-- just lost, for as long as the cache kept it.
CREATE OR REPLACE FUNCTION authz_notify_principal(pid uuid) RETURNS void
    LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('cradle_authz', 'principal:' || dependants.id)
    FROM (
        WITH RECURSIVE dep(id) AS (
            SELECT pid
            UNION
            SELECT p.id FROM positions p JOIN dep
                ON (p.reports_to = dep.id AND p.seat_type = 'agent') OR p.implicit_for = dep.id
        ) SELECT id FROM dep
    ) AS dependants;
END
$$;

CREATE OR REPLACE FUNCTION authz_notify_for(tbl text, rec jsonb) RETURNS void
    LANGUAGE plpgsql AS $$
BEGIN
    IF tbl = 'principals' THEN
        PERFORM authz_notify_principal((rec ->> 'id')::uuid);
    ELSIF tbl = 'principal_groups' THEN
        PERFORM authz_notify_principal((rec ->> 'principal_id')::uuid);
    ELSIF tbl = 'data_restrictions' AND rec ->> 'scope' = 'principal' THEN
        PERFORM authz_notify_principal((rec ->> 'target_id')::uuid);
    ELSIF tbl = 'position_holders' THEN
        PERFORM pg_notify('cradle_authz', 'principal:' || (rec ->> 'holder_id'));
    ELSIF tbl IN ('delegations', 'seat_budgets') THEN
        PERFORM authz_notify_principal((rec ->> 'seat_id')::uuid);
    ELSE
        PERFORM pg_notify('cradle_authz', '*');
    END IF;
END
$$;

CREATE OR REPLACE FUNCTION authz_notify_row() RETURNS trigger
    LANGUAGE plpgsql AS $$
BEGIN
    -- An UPDATE can move a row between principals, so both sides are told.
    IF TG_OP <> 'INSERT' THEN
        PERFORM authz_notify_for(TG_TABLE_NAME, to_jsonb(OLD));
    END IF;
    IF TG_OP <> 'DELETE' THEN
        PERFORM authz_notify_for(TG_TABLE_NAME, to_jsonb(NEW));
    END IF;
    RETURN NULL;
END
$$;

CREATE OR REPLACE FUNCTION authz_notify_all() RETURNS trigger
    LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('cradle_authz', '*');
    RETURN NULL;
END
$$;

CREATE OR REPLACE TRIGGER principals_changed
    AFTER INSERT OR UPDATE OR DELETE ON principals
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE OR REPLACE TRIGGER principal_groups_changed
    AFTER INSERT OR UPDATE OR DELETE ON principal_groups
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE OR REPLACE TRIGGER group_functions_changed
    AFTER INSERT OR UPDATE OR DELETE ON group_functions
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE OR REPLACE TRIGGER data_restrictions_changed
    AFTER INSERT OR UPDATE OR DELETE ON data_restrictions
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE OR REPLACE TRIGGER system_functions_changed
    AFTER INSERT OR UPDATE OR DELETE ON system_functions
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();

-- TRUNCATE fires no row triggers, so each table says "everything" instead.
CREATE OR REPLACE TRIGGER principals_truncated
    AFTER TRUNCATE ON principals FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
CREATE OR REPLACE TRIGGER principal_groups_truncated
    AFTER TRUNCATE ON principal_groups FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
CREATE OR REPLACE TRIGGER group_functions_truncated
    AFTER TRUNCATE ON group_functions FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
CREATE OR REPLACE TRIGGER data_restrictions_truncated
    AFTER TRUNCATE ON data_restrictions FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
CREATE OR REPLACE TRIGGER system_functions_truncated
    AFTER TRUNCATE ON system_functions FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
"""


def init_schema(conn: DbConn) -> None:
    """Create the authorization tables if absent. Idempotent.

    Applied once per process at startup, never per request — the same reasoning
    that moved ``db.init_schema`` out of the request path.
    """
    with conn.cursor() as cur:
        cur.execute(_SCHEMA)
    conn.commit()


def ensure_principal(
    conn: DbConn,
    principal_id: str,
    *,
    kind: str = "human",
    owner_id: str | None = None,
    tenant_id: str | None = None,
) -> None:
    """Make sure a principal row exists for ``principal_id``. Idempotent.

    Called at registration, and again at login so that deployments predating
    this framework acquire principal rows as their users sign in — which is what
    lets the whole feature ship without a backfill or a migration.

    Deliberately does **not** update an existing row: a principal's kind, owner
    and tenant are set when it is created, and quietly rewriting them on every
    login would let an authentication path change an authorization fact.
    """
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO principals (id, kind, owner_id, tenant_id) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
            (uuid.UUID(principal_id), kind, owner_id, tenant_id),
        )
    conn.commit()


def load_principal(conn: DbConn, principal_id: str) -> Principal | None:
    """The stored principal — kind, owner, tenant — or None if there is none.

    What an adapter builds a request's ``Principal`` from, so its tenant comes
    from the database rather than a token, where it would outlive a change by up
    to ``JWT_TTL_HOURS``. Read through ``cache.PermissionCache`` in practice.
    """
    try:
        key = uuid.UUID(principal_id)
    except ValueError:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT id, kind, owner_id, tenant_id FROM principals WHERE id = %s", (key,))
        row = cur.fetchone()
    if row is None or row["kind"] == "position":
        # A position never calls anything, so there is no caller to build.
        return None
    return Principal(
        id=str(row["id"]),
        kind=row["kind"],
        owner_id=None if row["owner_id"] is None else str(row["owner_id"]),
        tenant_id=None if row["tenant_id"] is None else str(row["tenant_id"]),
    )


def load_holdings(conn: DbConn, holder_id: str) -> frozenset[str]:
    """The live seats ``holder_id`` holds now — never a retired position.

    Read through ``cache.PermissionCache.holdings`` in practice; a change to
    ``position_holders`` notifies the holder, so the cache forgets on commit.
    """
    try:
        key = uuid.UUID(holder_id)
    except ValueError:
        return frozenset()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT h.position_id FROM position_holders h "
            "JOIN positions p ON p.id = h.position_id "
            "WHERE h.holder_id = %s AND h.until IS NULL AND p.retired_at IS NULL",
            (key,),
        )
        return frozenset(str(row["position_id"]) for row in cur.fetchall())


def load_seat_titles(conn: DbConn, seat_ids: frozenset[str]) -> list[dict[str, str]]:
    """``{id, title}`` for each of ``seat_ids``, ordered by title — for offering
    a caller the seats they hold before they act in any of them."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, title FROM positions WHERE id = ANY(%s) ORDER BY title",
                    ([uuid.UUID(s) for s in seat_ids],))
        return [{"id": str(r["id"]), "title": r["title"]} for r in cur.fetchall()]
