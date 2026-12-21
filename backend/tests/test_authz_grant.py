"""Tests for scripts/authz_grant.py — how the first administrator comes to exist."""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent import auth, db
from agent.authz import registry
from agent.authz import schema as authz_schema
from agent.settings import Settings
from scripts import authz_grant, register_functions
from tests.events.conftest import wait_until


def _user(conn: db.DbConn, email: str = "ops@example.com") -> str:
    user = db.create_user(conn, email, auth.hash_password("pass1234", rounds=4))
    return user.id


def _rows(url: str, query: str) -> list[dict]:
    with psycopg.connect(url, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute(query)
        return cur.fetchall()


def test_grant_creates_the_group_with_every_admin_capability(db_conn: db.DbConn) -> None:
    uid = _user(db_conn)
    granted = authz_grant.grant(db_conn, "ops@example.com")

    assert granted.principal_id == uid and granted.group_created and granted.joined
    assert granted.capabilities_added >= 4
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT f.key FROM group_functions gf JOIN system_functions f "
            "ON f.id = gf.function_id WHERE gf.group_id = %s", (granted.group_id,))
        keys = {r["key"] for r in cur.fetchall()}
    assert keys and all(k.startswith(("authz_", "org_", "inbox:", "buddy:")) for k in keys)
    assert {"buddy:read", "buddy:withhold"} <= keys, "the administrator's own buddy (#114)"
    assert any(k.startswith("org_") for k in keys), "the chart is the framework's too"
    assert {"inbox:list", "inbox:read", "inbox:decide", "inbox:message"} <= keys,         "without them nobody could ever be granted the inbox"
    assert not keys & {"inbox:ask", "inbox:reply", "inbox:follow"}, "agents' own, implicit"


def test_grant_is_idempotent(db_conn: db.DbConn) -> None:
    _user(db_conn)
    authz_grant.grant(db_conn, "ops@example.com")
    again = authz_grant.grant(db_conn, "ops@example.com")
    assert (again.group_created, again.capabilities_added, again.joined) == (False, 0, False)


def test_a_retired_admin_capability_is_not_granted(db_conn: db.DbConn) -> None:
    _user(db_conn)
    authz_grant.grant(db_conn, "ops@example.com")  # syncs the registry
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO system_functions (id, key, module, function, retired_at) "
                    "VALUES (gen_random_uuid(), 'authz_old:thing', 'm', 'f', now())")
    db_conn.commit()
    _user(db_conn, "second@example.com")
    granted = authz_grant.grant(db_conn, "second@example.com", "second-admins")
    with db_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM group_functions gf JOIN system_functions f "
                    "ON f.id = gf.function_id WHERE gf.group_id = %s AND f.key = "
                    "'authz_old:thing'", (granted.group_id,))
        assert cur.fetchone()["n"] == 0  # type: ignore[index]


def test_the_group_lands_in_the_users_tenant(db_conn: db.DbConn) -> None:
    uid = _user(db_conn)
    authz_schema.ensure_principal(db_conn, uid, tenant_id="00000000-0000-0000-0000-00000000000a")
    granted = authz_grant.grant(db_conn, "ops@example.com")
    with db_conn.cursor() as cur:
        cur.execute("SELECT tenant_id FROM groups WHERE id = %s", (granted.group_id,))
        assert str(cur.fetchone()["tenant_id"]).endswith("0a")  # type: ignore[index]


def test_an_unregistered_email_is_refused(db_conn: db.DbConn) -> None:
    with pytest.raises(authz_grant.GrantError, match="register first"):
        authz_grant.grant(db_conn, "ghost@example.com")


# ── The command line ────────────────────────────────────────────────


def test_main_grants_and_audits(
    per_user_settings: Settings, db_conn: db.DbConn, capsys: pytest.CaptureFixture[str],
) -> None:
    _user(db_conn)
    assert authz_grant.main(["--email", "ops@example.com"], settings=per_user_settings) == 0
    assert "is in 'authz-admins'" in capsys.readouterr().out

    [row] = _rows(per_user_settings.app_db_url,
                  "SELECT actor_kind, event_key, source, details FROM audit_log")
    assert (row["actor_kind"], row["event_key"], row["source"]) == (
        "operator", "authz_group.bootstrap.succeeded", "scripts.authz_grant")
    assert row["details"]["group"] == "authz-admins"


def test_main_reports_an_unknown_email_without_a_traceback(
    per_user_settings: Settings, capsys: pytest.CaptureFixture[str],
) -> None:
    assert authz_grant.main(["--email", "ghost@example.com"], settings=per_user_settings) == 1
    assert "register first" in capsys.readouterr().err


def test_main_refuses_single_fabric_mode(
    single_settings: Settings, capsys: pytest.CaptureFixture[str],
) -> None:
    assert authz_grant.main(["--email", "a@b.c"], settings=single_settings) == 2
    assert "not per-user" in capsys.readouterr().err


# ── CAPABILITIES: domain capabilities for the first administrator ───

DOMAIN = [
    registry.CapabilityRecord(key="example_employee:read", kind="service", module="m", function="a",
                              risk_class="read"),
    registry.CapabilityRecord(key="example_employee:update", kind="service", module="m", function="b",
                              risk_class="write"),
    registry.CapabilityRecord(key="payroll:run", kind="service", module="m", function="c",
                              risk_class="irreversible"),
    registry.CapabilityRecord(key="example_invoice:send", kind="tool", module="m", function="d",
                              risk_class="external"),
]


@pytest.fixture
def domain_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The shipped registry plus a few domain capabilities — the registry sync
    authz-grant runs would otherwise retire capabilities only a test inserted."""
    path = tmp_path / "registry.json"
    path.write_text(register_functions.render(
        sorted([*registry.load()[0], *DOMAIN], key=lambda c: c.key)), encoding="utf-8")
    monkeypatch.setattr(registry, "REGISTRY_PATH", path)


def _group_keys(conn: db.DbConn, gid: str) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT f.key FROM group_grants gf JOIN system_functions f "
                    "ON f.id = gf.function_id WHERE gf.group_id = %s", (gid,))
        return {r["key"] for r in cur.fetchall()}  # explicit grants and live patterns (#68)


PERSON_INBOX = {"inbox:list", "inbox:read", "inbox:decide", "inbox:message"}


@pytest.mark.usefixtures("domain_registry")
@pytest.mark.parametrize(("patterns", "expected"), [
    (["payroll:run"], {"payroll:run"}),
    (["example_employee:*"], {"example_employee:read", "example_employee:update"}),
    (["example_employee:read", "example_invoice:*"], {"example_employee:read", "example_invoice:send"}),
    # "*" is every live capability: the template's own inbox ones, and in a project
    # its own domain's too — whatever the shipped registry holds besides authz_/org_/buddy:.
    (["*"], {"example_employee:read", "example_employee:update", "payroll:run", "example_invoice:send",
             *(c.key for c in registry.load()[0]
               if not c.key.startswith(("authz_", "org_", "buddy:")))}),
])
def test_patterns_add_domain_capabilities_to_the_admin_group(
    db_conn: db.DbConn, patterns: list[str], expected: set[str],
) -> None:
    _user(db_conn)
    granted = authz_grant.grant(db_conn, "ops@example.com", patterns=patterns)

    keys = _group_keys(db_conn, granted.group_id)
    base = {k for k in keys if k.startswith(("authz_", "org_", "buddy:"))} | PERSON_INBOX
    assert keys - base == expected - PERSON_INBOX
    assert any(k.startswith("authz_") for k in keys), "admin capabilities still granted"
    assert {k for k, _ in granted.domain_added} == expected - PERSON_INBOX


@pytest.mark.usefixtures("domain_registry")
@pytest.mark.parametrize(("pattern", "reason"), [
    ("payroll:approve", "matches no capability"),
    ("payrol:*", "matches no capability"),
    ("payroll", "is not a capability pattern"),
])
def test_a_bad_pattern_grants_nothing_at_all(
    db_conn: db.DbConn, pattern: str, reason: str,
) -> None:
    _user(db_conn)
    with pytest.raises(authz_grant.GrantError, match=reason):
        authz_grant.grant(db_conn, "ops@example.com", patterns=["example_employee:*", pattern])
    db_conn.rollback()
    with db_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM groups")
        assert cur.fetchone()["n"] == 0  # type: ignore[index]


@pytest.mark.usefixtures("domain_registry")
def test_a_pattern_matching_only_retired_capabilities_is_refused(db_conn: db.DbConn) -> None:
    _user(db_conn)
    authz_grant.grant(db_conn, "ops@example.com")
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO system_functions (id, key, module, function, retired_at) "
                    "VALUES (gen_random_uuid(), 'legacy:export', 'm', 'f', now())")
    db_conn.commit()
    with pytest.raises(authz_grant.GrantError, match="only retired"):
        authz_grant.grant(db_conn, "ops@example.com", patterns=["legacy:*"])


@pytest.mark.usefixtures("domain_registry")
def test_patterns_are_idempotent(db_conn: db.DbConn) -> None:
    _user(db_conn)
    authz_grant.grant(db_conn, "ops@example.com", patterns=["example_employee:*"])
    again = authz_grant.grant(db_conn, "ops@example.com", patterns=["example_employee:*"])
    assert (again.capabilities_added, again.domain_added) == (0, ())


@pytest.mark.usefixtures("domain_registry")
def test_main_lists_what_it_handed_out_and_audits_it(
    per_user_settings: Settings, db_conn: db.DbConn, capsys: pytest.CaptureFixture[str],
) -> None:
    _user(db_conn)
    argv = ["--email", "ops@example.com", "--capabilities", "example_employee:read,payroll:*",
            "--capabilities", "example_invoice:send"]
    assert authz_grant.main(argv, settings=per_user_settings) == 0
    out = capsys.readouterr().out
    assert "domain capabilities added: example_employee:read, example_invoice:send, payroll:run" in out
    assert "irreversible or external: example_invoice:send (external), payroll:run (irreversible)" in out

    [row] = _rows(per_user_settings.app_db_url, "SELECT details FROM audit_log")
    assert row["details"]["patterns"] == ["example_employee:read", "payroll:*", "example_invoice:send"]
    assert row["details"]["capabilities"] == ["example_employee:read", "example_invoice:send", "payroll:run"]


@pytest.mark.usefixtures("domain_registry")
def test_main_reports_a_bad_pattern_without_a_traceback(
    per_user_settings: Settings, db_conn: db.DbConn, capsys: pytest.CaptureFixture[str],
) -> None:
    _user(db_conn)
    argv = ["--email", "ops@example.com", "--capabilities", "employe:*"]
    assert authz_grant.main(argv, settings=per_user_settings) == 1
    assert "'employe:*' matches no capability — nothing was granted" in capsys.readouterr().err


def test_the_bootstrapped_admin_can_build_a_domain_group_in_the_ui(
    domain_registry: None, per_user_client: TestClient, postgres_url: str,
) -> None:
    """Done-when of Major Task 4b: the reach rule now lets the first administrator
    hand out what authz-grant gave them — and still nothing more."""
    token = per_user_client.post("/api/register", json={
        "email": "ops@example.com", "password": "pass1234"}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    with psycopg.connect(postgres_url, row_factory=dict_row) as conn:
        authz_grant.grant(conn, "ops@example.com", patterns=["example_employee:*"])
    assert wait_until(lambda: per_user_client.post(
        "/api/admin/groups", headers=auth, json={"name": "hr-staff"}).status_code == 201)
    [group] = [g for g in per_user_client.get("/api/admin/groups", headers=auth).json()["items"]
               if g["name"] == "hr-staff"]

    ok = per_user_client.put(f"/api/admin/groups/{group['id']}/capabilities/example_employee:read",
                             headers=auth)
    beyond = per_user_client.put(f"/api/admin/groups/{group['id']}/capabilities/payroll:run",
                                 headers=auth)
    assert ok.status_code == 204
    assert beyond.status_code == 403
    assert "do not hold: payroll:run" in beyond.json()["detail"]


def test_grant_works_on_a_database_the_backend_never_started_on(fresh_database: str) -> None:
    """authz-grant prepares the schema as startup does — migrations included, or
    the authorization triggers would query tables that do not exist yet."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(fresh_database, row_factory=dict_row) as conn:
        db.init_schema(conn)
        db.create_user(conn, "first@example.com", "hash")
        authz_grant.grant(conn, "first@example.com")
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM schema_migrations")
            row = cur.fetchone()
    assert row is not None and row["n"] >= 2


def test_a_person_holding_a_seat_is_warned_the_group_will_not_apply(
    per_user_settings: Settings, db_conn: db.DbConn, capsys: pytest.CaptureFixture[str],
) -> None:
    uid = _user(db_conn)
    assert authz_grant.grant(db_conn, "ops@example.com").seats == ()  # creates the schema too
    seat = "11111111-1111-1111-1111-111111111111"
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO principals (id, kind) VALUES (%s, 'position')", (seat,))
        cur.execute("INSERT INTO positions (id, title, created_by) VALUES (%s, 'Office Manager', %s)",
                    (seat, uid))
        cur.execute("INSERT INTO position_holders (position_id, holder_id) VALUES (%s, %s)",
                    (seat, uid))
    db_conn.commit()
    assert authz_grant.grant(db_conn, "ops@example.com").seats == ("Office Manager",)
    assert authz_grant.main(["--email", "ops@example.com"], settings=per_user_settings) == 0
    err = capsys.readouterr().err
    assert "WARNING" in err and "Office Manager" in err and "seat's groups only" in err


def test_no_warning_without_a_seat(
    per_user_settings: Settings, db_conn: db.DbConn, capsys: pytest.CaptureFixture[str],
) -> None:
    _user(db_conn)
    assert authz_grant.main(["--email", "ops@example.com"], settings=per_user_settings) == 0
    assert "WARNING" not in capsys.readouterr().err
