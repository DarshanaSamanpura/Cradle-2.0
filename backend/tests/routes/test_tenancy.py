"""Tenancy end to end: an operator places each tenant's first administrator, who
invites the rest by email; people join once the application has verified their
email; nothing crosses between tenants (CRADLE-DECISIONS.md #52, #53)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent import auth, db
from agent.authz import tenancy
from agent.authz.schema import ensure_principal
from agent.server import create_app
from agent.settings import Settings
from scripts import authz_grant
from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _register, _sql

Headers = dict[str, str]


@pytest.fixture
def verified() -> Iterator[set[str]]:
    """The application's verifier: an email counts as verified once added here."""
    emails: set[str] = set()
    tenancy.install_email_verifier(lambda _user_id, email: email in emails)
    yield emails
    tenancy.install_email_verifier(None)


def _tenant_admin(client: TestClient, url: str, email: str, tenant: str) -> Headers:
    _, headers = _register(client, email)
    with psycopg.connect(url, row_factory=dict_row) as conn:
        authz_grant.grant(conn, email, tenant_name=tenant)
    assert wait_until(lambda: client.get("/api/admin/invitations",
                                         headers=headers).status_code == 200)
    return headers


def _invite(client: TestClient, admin: Headers, email: str) -> dict[str, Any]:
    response = client.post("/api/admin/invitations", json={"email": email}, headers=admin)
    assert response.status_code == 201, response.text
    return response.json()


def _tenant_of(url: str, email: str) -> Any:
    rows = _sql(url, "SELECT p.tenant_id FROM principals p JOIN users u ON u.id = p.id "
                     "WHERE u.email = %s", email)
    return rows[0]["tenant_id"]


def _emails(client: TestClient, admin: Headers) -> set[str]:
    return {p["email"] for p in client.get("/api/admin/principals", headers=admin).json()["items"]}


def _login(client: TestClient, email: str) -> Headers:
    body = client.post("/api/login", json={"email": email, "password": "pass1234"}).json()
    return {"Authorization": f"Bearer {body['token']}"}


@pytest.fixture
def garages(per_user_client: TestClient, postgres_url: str) -> dict[str, Headers]:
    c = per_user_client
    return {"a": _tenant_admin(c, postgres_url, "a-admin@example.com", "Garage A"),
            "b": _tenant_admin(c, postgres_url, "b-admin@example.com", "Garage B")}


def test_a_verified_invitee_joins_and_each_tenant_sees_only_its_own(
        per_user_client: TestClient, postgres_url: str, garages: dict[str, Headers],
        verified: set[str]) -> None:
    c = per_user_client
    verified.update({"mia@example.com", "ben@example.com"})
    _invite(c, garages["a"], "mia@example.com")
    _invite(c, garages["b"], "ben@example.com")
    _register(c, "mia@example.com")
    _register(c, "ben@example.com")

    assert _tenant_of(postgres_url, "mia@example.com") == _tenant_of(
        postgres_url, "a-admin@example.com")
    assert _emails(c, garages["a"]) == {"a-admin@example.com", "mia@example.com"}
    assert _emails(c, garages["b"]) == {"b-admin@example.com", "ben@example.com"}
    assert c.get("/api/admin/invitations", headers=garages["a"]).json()["items"][0]["accepted_at"]


def test_an_unverified_email_does_not_join_until_verified(
        per_user_client: TestClient, postgres_url: str, garages: dict[str, Headers],
        verified: set[str]) -> None:
    c = per_user_client
    _invite(c, garages["a"], "mia@example.com")
    _, mia = _register(c, "mia@example.com")  # e.g. someone else claiming her address
    assert _tenant_of(postgres_url, "mia@example.com") is None
    assert c.post("/api/me/invitation", headers=mia).status_code == 409

    verified.add("mia@example.com")  # the application's own check succeeded
    response = c.post("/api/me/invitation", headers=mia)
    assert response.status_code == 200
    assert _tenant_of(postgres_url, "mia@example.com") == _tenant_of(
        postgres_url, "a-admin@example.com")
    assert c.post("/api/me/invitation", headers=mia).status_code == 409  # set once
    assert c.post("/api/me/invitation").status_code == 401


def test_a_verified_person_joins_at_their_next_sign_in(
        per_user_client: TestClient, postgres_url: str, garages: dict[str, Headers],
        verified: set[str]) -> None:
    _register(per_user_client, "mia@example.com")
    _invite(per_user_client, garages["a"], "mia@example.com")
    verified.add("mia@example.com")
    _login(per_user_client, "mia@example.com")
    assert _tenant_of(postgres_url, "mia@example.com") is not None


def test_without_a_verifier_nobody_joins(per_user_client: TestClient, postgres_url: str,
                                         garages: dict[str, Headers]) -> None:
    assert not tenancy.email_verifier_installed()
    _invite(per_user_client, garages["a"], "mia@example.com")
    _register(per_user_client, "mia@example.com")
    assert _tenant_of(postgres_url, "mia@example.com") is None


def test_a_failing_verifier_verifies_nothing() -> None:
    def broken(_user_id: str, _email: str) -> bool:
        raise RuntimeError("mail service down")

    tenancy.install_email_verifier(broken)
    try:
        assert tenancy.email_verified("u", "mia@example.com") is False
    finally:
        tenancy.install_email_verifier(None)


@pytest.mark.parametrize("case", ["revoked", "expired", "uninvited"])
def test_an_invitation_that_cannot_be_used(per_user_client: TestClient, postgres_url: str,
                                           garages: dict[str, Headers], verified: set[str],
                                           case: str) -> None:
    c = per_user_client
    verified.add("mia@example.com")
    if case != "uninvited":
        created = _invite(c, garages["a"], "mia@example.com")
    if case == "revoked":
        assert c.delete(f"/api/admin/invitations/{created['id']}",
                        headers=garages["a"]).status_code == 204
    elif case == "expired":
        _sql(postgres_url, "UPDATE tenant_invitations SET expires_at = now() - interval '1 s'")
    _register(c, "mia@example.com")
    assert _tenant_of(postgres_url, "mia@example.com") is None


def test_invitations_are_per_tenant(per_user_client: TestClient,
                                    garages: dict[str, Headers]) -> None:
    c = per_user_client
    created = _invite(c, garages["a"], "Mia@Example.com ")
    assert created["email"] == "mia@example.com" and created["accepted_at"] is None
    again = c.post("/api/admin/invitations", json={"email": "mia@example.com"},
                   headers=garages["a"])
    assert again.status_code == 409 and "open invitation" in again.json()["detail"]
    assert c.get("/api/admin/invitations", headers=garages["b"]).json()["items"] == []
    assert c.delete(f"/api/admin/invitations/{created['id']}",
                    headers=garages["b"]).status_code == 404
    assert c.delete(f"/api/admin/invitations/{created['id']}",
                    headers=garages["a"]).status_code == 204
    assert c.delete(f"/api/admin/invitations/{created['id']}",
                    headers=garages["a"]).status_code == 404
    assert c.post("/api/admin/invitations", json={"email": "not-an-email"},
                  headers=garages["a"]).status_code == 403


def test_the_oldest_invitation_wins(per_user_client: TestClient, postgres_url: str,
                                    garages: dict[str, Headers], verified: set[str]) -> None:
    verified.add("mia@example.com")
    _invite(per_user_client, garages["b"], "mia@example.com")
    _invite(per_user_client, garages["a"], "mia@example.com")
    _register(per_user_client, "mia@example.com")
    assert _tenant_of(postgres_url, "mia@example.com") == _tenant_of(
        postgres_url, "b-admin@example.com")


def test_a_tenantless_administrator_has_no_tenant_to_invite_into(
        per_user_client: TestClient, postgres_url: str) -> None:
    _, headers = _register(per_user_client, "ops@example.com")
    with psycopg.connect(postgres_url, row_factory=dict_row) as conn:
        authz_grant.grant(conn, "ops@example.com")
    assert wait_until(lambda: per_user_client.get(
        "/api/admin/groups", headers=headers).status_code == 200)
    response = per_user_client.post("/api/admin/invitations", json={"email": "x@example.com"},
                                    headers=headers)
    assert response.status_code == 403 and "not in a tenant" in response.json()["detail"]


def test_someone_holding_something_is_not_moved_by_an_invitation(
        per_user_settings: Settings, postgres_url: str, verified: set[str]) -> None:
    with TestClient(create_app(per_user_settings, seed_fn=lambda *_a, **_k: {})) as c:
        admin = _tenant_admin(c, postgres_url, "a-admin@example.com", "Garage A")
        _register(c, "ops@example.com")
        with psycopg.connect(postgres_url, row_factory=dict_row) as conn:
            authz_grant.grant(conn, "ops@example.com")  # an admin group outside any tenant
        _invite(c, admin, "ops@example.com")
        verified.add("ops@example.com")
        _login(c, "ops@example.com")
        assert _tenant_of(postgres_url, "ops@example.com") is None
        assert not _sql(postgres_url, "SELECT 1 FROM tenant_invitations "
                                      "WHERE accepted_at IS NOT NULL")


# ── The placement rule itself ───────────────────────────────────────


def _principal(conn: db.DbConn, email: str) -> str:
    user = db.create_user(conn, email, auth.hash_password("pass1234", rounds=4))
    ensure_principal(conn, user.id)
    return user.id


def test_a_tenant_is_set_once(db_conn: db.DbConn) -> None:
    pid = _principal(db_conn, "mia@example.com")
    garage_a, created = tenancy.ensure_tenant(db_conn, " Garage A ")
    assert created and tenancy.ensure_tenant(db_conn, "Garage A") == (garage_a, False)
    garage_b, _ = tenancy.ensure_tenant(db_conn, "Garage B")

    assert tenancy.place(db_conn, pid, garage_a) is True
    assert tenancy.place(db_conn, pid, garage_a) is False
    with pytest.raises(tenancy.TenancyError, match="another tenant"):
        tenancy.place(db_conn, pid, garage_b)
    with pytest.raises(tenancy.TenancyError, match="needs a name"):
        tenancy.ensure_tenant(db_conn, "  ")
    with pytest.raises(tenancy.TenancyError, match="no such principal"):
        tenancy.place(db_conn, "00000000-0000-0000-0000-000000000001", garage_a)


def test_a_principal_holding_something_is_not_placed(db_conn: db.DbConn) -> None:
    pid = _principal(db_conn, "ops@example.com")
    authz_grant.grant(db_conn, "ops@example.com")  # now holds the null tenant's admin group
    garage_a, _ = tenancy.ensure_tenant(db_conn, "Garage A")
    with pytest.raises(tenancy.TenancyError, match="already holds"):
        tenancy.place(db_conn, pid, garage_a)
    db_conn.rollback()
    with pytest.raises(authz_grant.GrantError, match="already holds"):
        authz_grant.grant(db_conn, "ops@example.com", tenant_name="Garage A")


def test_authz_grant_reports_and_audits_the_tenant(per_user_settings: Settings,
                                                   postgres_url: str,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    with psycopg.connect(postgres_url, row_factory=dict_row) as conn:
        _principal(conn, "a-admin@example.com")
    argv = ["--email", "a-admin@example.com", "--tenant", "Garage A"]
    assert authz_grant.main(argv, per_user_settings) == 0
    assert "tenant 'Garage A' (created); placed in it" in capsys.readouterr().out
    assert authz_grant.main(argv, per_user_settings) == 0
    assert "(existing); already in it" in capsys.readouterr().out
    rows = _sql(postgres_url, "SELECT tenant_id, details FROM audit_log "
                              "WHERE capability = 'authz_group:bootstrap'")
    tenant = _sql(postgres_url, "SELECT id FROM tenants")[0]["id"]
    assert rows and all(str(r["tenant_id"]) == str(tenant) for r in rows)
    assert rows[0]["details"]["tenant"] == "Garage A"
    assert authz_grant.main(["--email", "a-admin@example.com", "--tenant", "Garage B"],
                            per_user_settings) == 1
