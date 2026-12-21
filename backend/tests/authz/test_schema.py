"""Tests for agent/authz/schema.py, against a real PostgreSQL container.

The constraints here are the last line of defence for facts the application also
enforces — a human with an owner, a malformed restriction — so they are tested
against the database rather than against the Python that usually gets there
first. A constraint that exists but does not fire is worse than none, because it
reads as protection.
"""

from __future__ import annotations

import uuid

import psycopg
import pytest

from agent.authz import schema
from agent.db import DbConn


def _new_id() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def conn(db_conn: DbConn) -> DbConn:
    """db_conn already applies both schemas via conftest's _reset_tables."""
    return db_conn


# ── Tables ──────────────────────────────────────────────────────────


def test_all_authorization_tables_exist(conn: DbConn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public'"
        )
        names = {row["table_name"] for row in cur.fetchall()}
    for table in (
        "principals", "groups", "group_functions", "principal_groups",
        "system_functions", "system_events", "data_restrictions",
    ):
        assert table in names, f"{table} was not created"


def test_init_schema_is_idempotent(conn: DbConn) -> None:
    """It runs on every startup, so a second pass must be a no-op."""
    schema.init_schema(conn)
    schema.init_schema(conn)


def test_users_table_is_untouched(conn: DbConn) -> None:
    """This phase deliberately alters no existing table — that would be the
    trigger for needing a migration framework."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'users'"
        )
        columns = {row["column_name"] for row in cur.fetchall()}
    assert columns == {"id", "email", "password_hash", "created_at"}


# ── Principal constraints ───────────────────────────────────────────


def test_human_with_an_owner_is_rejected_by_the_database(conn: DbConn) -> None:
    """Principal.__post_init__ rejects this too. Both, because the Python guard
    only covers principals built through the dataclass."""
    owner, child = _new_id(), _new_id()
    schema.ensure_principal(conn, owner, kind="human")
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO principals (id, kind, owner_id) VALUES (%s, 'human', %s)",
                (uuid.UUID(child), uuid.UUID(owner)),
            )
    conn.rollback()


def test_self_ownership_is_rejected(conn: DbConn) -> None:
    pid = uuid.uuid4()
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO principals (id, kind, owner_id) VALUES (%s, 'agent', %s)",
                (pid, pid),
            )
    conn.rollback()


def test_unknown_kind_is_rejected(conn: DbConn) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO principals (id, kind) VALUES (%s, 'service')",
                (uuid.uuid4(),),
            )
    conn.rollback()


def test_a_buddy_may_own_and_be_owned_correctly(conn: DbConn) -> None:
    owner, buddy = _new_id(), _new_id()
    schema.ensure_principal(conn, owner, kind="human")
    schema.ensure_principal(conn, buddy, kind="agent", owner_id=owner)
    with conn.cursor() as cur:
        cur.execute("SELECT kind, owner_id FROM principals WHERE id = %s", (uuid.UUID(buddy),))
        row = cur.fetchone()
    assert row is not None
    assert row["kind"] == "agent"
    assert str(row["owner_id"]) == owner


# ── ensure_principal ────────────────────────────────────────────────


def test_ensure_principal_is_idempotent(conn: DbConn) -> None:
    pid = _new_id()
    schema.ensure_principal(conn, pid, kind="human")
    schema.ensure_principal(conn, pid, kind="human")
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM principals WHERE id = %s", (uuid.UUID(pid),))
        row = cur.fetchone()
    assert row is not None and row["n"] == 1


def test_ensure_principal_does_not_rewrite_an_existing_row(conn: DbConn) -> None:
    """Login calls this on every sign-in. If it updated, an authentication path
    could quietly change an authorization fact — a principal's kind, owner or
    tenant is decided once, when it is created."""
    owner, buddy = _new_id(), _new_id()
    schema.ensure_principal(conn, owner, kind="human")
    schema.ensure_principal(conn, buddy, kind="agent", owner_id=owner)
    schema.ensure_principal(conn, buddy, kind="human")  # would be a downgrade

    with conn.cursor() as cur:
        cur.execute("SELECT kind, owner_id FROM principals WHERE id = %s", (uuid.UUID(buddy),))
        row = cur.fetchone()
    assert row is not None
    assert row["kind"] == "agent"
    assert str(row["owner_id"]) == owner


# ── Tenancy ─────────────────────────────────────────────────────────


def test_group_names_are_unique_within_a_tenant(conn: DbConn) -> None:
    tenant = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO groups (id, name, tenant_id) VALUES (%s, 'analysts', %s)",
            (uuid.uuid4(), tenant),
        )
    conn.commit()
    with pytest.raises(psycopg.errors.UniqueViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO groups (id, name, tenant_id) VALUES (%s, 'analysts', %s)",
                (uuid.uuid4(), tenant),
            )
    conn.rollback()


def test_the_same_group_name_is_allowed_in_different_tenants(conn: DbConn) -> None:
    """The point of tenancy: two customers may each have an 'analysts' group
    without one of them being told the name is taken."""
    for _ in range(2):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO groups (id, name, tenant_id) VALUES (%s, 'analysts', %s)",
                (uuid.uuid4(), uuid.uuid4()),
            )
    conn.commit()
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM groups WHERE name = 'analysts'")
        row = cur.fetchone()
    assert row is not None and row["n"] == 2


def test_single_tenant_group_names_still_collide(conn: DbConn) -> None:
    """The subtle one. PostgreSQL treats NULLs as distinct in a UNIQUE index by
    default, so without NULLS NOT DISTINCT a single-tenant deployment — every
    tenant_id NULL — could create 'analysts' twice and silently split its own
    grants across two groups."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO groups (id, name) VALUES (%s, 'analysts')", (uuid.uuid4(),))
    conn.commit()
    with pytest.raises(psycopg.errors.UniqueViolation):
        with conn.cursor() as cur:
            cur.execute("INSERT INTO groups (id, name) VALUES (%s, 'analysts')", (uuid.uuid4(),))
    conn.rollback()


# ── Restriction shape ───────────────────────────────────────────────


def _insert_restriction(conn: DbConn, denied: str, predicate: str | None) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO data_restrictions (id, scope, target_id, resource, "
            "denied_columns, row_predicate) VALUES (%s, 'group', %s, 'example_employee', "
            "%s::jsonb, %s::jsonb)",
            (uuid.uuid4(), uuid.uuid4(), denied, predicate),
        )


def test_a_well_formed_restriction_is_accepted(conn: DbConn) -> None:
    _insert_restriction(conn, '["salary"]', '{"field":"department","op":"eq","value":"finance"}')
    conn.commit()


def test_denied_columns_must_be_an_array(conn: DbConn) -> None:
    """A restriction written as an object rather than a list would evaluate to
    'nothing denied' if the shape were never checked — failing open, silently."""
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert_restriction(conn, '{"salary": true}', None)
    conn.rollback()


@pytest.mark.parametrize(
    "predicate",
    ['{"field":"department","op":"eq"}',
     '{"field":"department","value":"finance"}',
     '{"op":"eq","value":"finance"}',
     '"department = finance"'],
)
def test_malformed_row_predicates_are_rejected(conn: DbConn, predicate: str) -> None:
    """Including the SQL-fragment shape, which is what the constrained form
    exists to prevent."""
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert_restriction(conn, "[]", predicate)
    conn.rollback()


def test_row_predicate_may_be_absent(conn: DbConn) -> None:
    """A column-only restriction is legitimate — level 3 without level 4."""
    _insert_restriction(conn, '["salary"]', None)
    conn.commit()


# ── Capability registry constraints ─────────────────────────────────


def test_capability_keys_are_unique(conn: DbConn) -> None:
    for _ in range(1):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO system_functions (id, key, module, function) "
                "VALUES (%s, 'example_employee:read', 'm', 'f')",
                (uuid.uuid4(),),
            )
    conn.commit()
    with pytest.raises(psycopg.errors.UniqueViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO system_functions (id, key, module, function) "
                "VALUES (%s, 'example_employee:read', 'other', 'g')",
                (uuid.uuid4(),),
            )
    conn.rollback()


def test_unknown_risk_class_is_rejected(conn: DbConn) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO system_functions (id, key, module, function, risk_class) "
                "VALUES (%s, 'example_employee:read', 'm', 'f', 'catastrophic')",
                (uuid.uuid4(),),
            )
    conn.rollback()


def test_capability_kind_distinguishes_service_from_tool(conn: DbConn) -> None:
    """Not every capability is a service function — a PDF generator or OS access
    is granted and audited the same way without touching a business entity."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO system_functions (id, key, kind, module, function) "
            "VALUES (%s, 'pdf:create', 'tool', 'toolkits.pdf', 'create')",
            (uuid.uuid4(),),
        )
        cur.execute("SELECT kind FROM system_functions WHERE key = 'pdf:create'")
        row = cur.fetchone()
    conn.commit()
    assert row is not None and row["kind"] == "tool"


# ── Positions (migration 0001) ──────────────────────────────────────


def _position(conn: DbConn, *, reports_to: str | None = None, tenant: str | None = None,
              title: str = "AP Accountant") -> str:
    creator = _new_id()
    schema.ensure_principal(conn, creator, tenant_id=tenant)
    pid = _new_id()
    with conn.cursor() as cur:
        cur.execute("INSERT INTO principals (id, kind, tenant_id) VALUES (%s, 'position', %s)",
                    (pid, tenant))
        cur.execute("INSERT INTO positions (id, title, reports_to, tenant_id, created_by) "
                    "VALUES (%s, %s, %s, %s, %s)", (pid, title, reports_to, tenant, creator))
    conn.commit()
    return pid


def test_a_position_is_a_principal(conn: DbConn) -> None:
    pid = _position(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT kind FROM principals WHERE id = %s", (pid,))
        row = cur.fetchone()
    assert row is not None and row["kind"] == "position"


def test_a_position_cannot_have_an_owner(conn: DbConn) -> None:
    owner = _new_id()
    schema.ensure_principal(conn, owner)
    with pytest.raises(psycopg.errors.CheckViolation), conn.cursor() as cur:
        cur.execute("INSERT INTO principals (id, kind, owner_id) VALUES (%s, 'position', %s)",
                    (_new_id(), owner))
    conn.rollback()


def test_each_tenant_has_one_live_root(conn: DbConn) -> None:
    _position(conn)
    _position(conn, tenant="00000000-0000-0000-0000-00000000000a")  # another tenant: fine
    with pytest.raises(psycopg.errors.UniqueViolation):
        _position(conn, title="A second CEO")
    conn.rollback()


def test_a_position_never_loads_as_a_caller(conn: DbConn) -> None:
    assert schema.load_principal(conn, _position(conn)) is None


def test_holdings_are_the_live_seats_held_now(conn: DbConn) -> None:
    root = _position(conn)
    held, ended, retired = (_position(conn, reports_to=root, title=t)
                            for t in ("held", "ended", "retired"))
    person = _new_id()
    schema.ensure_principal(conn, person)
    with conn.cursor() as cur:
        for seat in (held, ended, retired):
            cur.execute("INSERT INTO position_holders (position_id, holder_id) VALUES (%s, %s)",
                        (seat, person))
        cur.execute("UPDATE position_holders SET until = now() WHERE position_id = %s", (ended,))
        cur.execute("UPDATE positions SET retired_at = now() WHERE id = %s", (retired,))
    conn.commit()

    assert schema.load_holdings(conn, person) == frozenset({held})
    assert schema.load_holdings(conn, "not-a-uuid") == frozenset()
