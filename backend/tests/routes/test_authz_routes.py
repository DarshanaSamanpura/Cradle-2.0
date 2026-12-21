"""The authorization HTTP surface, end to end against the real app and database."""

from __future__ import annotations

import uuid

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent.settings import Settings
from scripts import authz_grant
from tests.events.conftest import wait_until


def _register(client: TestClient, email: str) -> tuple[str, dict[str, str]]:
    body = client.post("/api/register", json={"email": email, "password": "pass1234"}).json()
    return body["user_id"], {"Authorization": f"Bearer {body['token']}"}


def _sql(url: str, query: str, *params: object) -> list[dict]:
    with psycopg.connect(url, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute(query, params)
        rows = cur.fetchall() if cur.description else []
        conn.commit()
        return rows


def _make_admin(url: str, email: str) -> None:
    with psycopg.connect(url, row_factory=dict_row) as conn:
        authz_grant.grant(conn, email)


def _eventually(client: TestClient, path: str, headers: dict[str, str], status: int) -> bool:
    """Grants reach the cache through a notification, a few milliseconds later."""
    return wait_until(lambda: client.get(path, headers=headers).status_code == status)


# ── Your own entitlements ───────────────────────────────────────────


def test_a_new_user_has_no_entitlements(per_user_client: TestClient) -> None:
    uid, auth = _register(per_user_client, "new@example.com")
    body = per_user_client.get("/api/me/entitlements", headers=auth).json()
    assert body == {
        "principal_id": uid, "kind": "human", "acting_for": uid, "seat_id": None,
        "tenant_id": None,
        "capabilities": [], "denied_columns": {}, "row_filters": {},
    }


def test_entitlements_reflect_grants_and_restrictions(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    uid, auth = _register(per_user_client, "admin@example.com")
    _make_admin(postgres_url, "admin@example.com")
    _sql(postgres_url,
         "INSERT INTO data_restrictions (id, scope, target_id, resource, denied_columns, "
         "row_predicate) VALUES (%s, 'principal', %s, 'example_employee', '[\"salary\"]', "
         "'{\"field\": \"department\", \"op\": \"eq\", \"value\": \"finance\"}')",
         uuid.uuid4(), uuid.UUID(uid))

    assert wait_until(lambda: per_user_client.get(
        "/api/me/entitlements", headers=auth).json()["denied_columns"] != {})
    body = per_user_client.get("/api/me/entitlements", headers=auth).json()
    assert "authz_group:list" in body["capabilities"]
    assert body["denied_columns"] == {"example_employee": ["salary"]}
    assert body["row_filters"] == {"example_employee": {
        "any_of": [], "all_of": [{"field": "department", "op": "eq", "value": "finance"}],
    }}


# ── 401 and 403 ─────────────────────────────────────────────────────


def test_no_token_is_401(per_user_client: TestClient) -> None:
    for path in ("/api/me/entitlements", "/api/admin/groups"):
        assert per_user_client.get(path).status_code == 401


def test_a_token_without_a_principal_row_is_401(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    """A token issued before the framework existed — signing in again fixes it."""
    uid, auth = _register(per_user_client, "old@example.com")
    _sql(postgres_url, "DELETE FROM principals WHERE id = %s", uuid.UUID(uid))
    assert _eventually(per_user_client, "/api/me/entitlements", auth, 401)
    assert "sign in again" in per_user_client.get(
        "/api/me/entitlements", headers=auth).json()["detail"]


def test_the_admin_catalogs_are_403_without_the_capability(per_user_client: TestClient) -> None:
    _, auth = _register(per_user_client, "nobody@example.com")
    for path, capability in (
        ("/api/admin/capabilities", "authz_capability:list"),
        ("/api/admin/events", "authz_event:list"),
        ("/api/admin/groups", "authz_group:list"),
        (f"/api/admin/groups/{uuid.uuid4()}", "authz_group:read"),
        ("/api/admin/principals", "authz_principal:list"),
        (f"/api/admin/principals/{uuid.uuid4()}", "authz_principal:read"),
    ):
        response = per_user_client.get(path, headers=auth)
        assert response.status_code == 403
        assert response.json() == {"detail": "not permitted", "capability": capability}


def test_a_refusal_is_audited(per_user_client: TestClient, postgres_url: str) -> None:
    uid, auth = _register(per_user_client, "curious@example.com")
    per_user_client.get("/api/admin/groups", headers=auth)
    assert wait_until(lambda: _sql(
        postgres_url, "SELECT 1 FROM audit_log WHERE actor_id = %s AND "
        "event_key = 'authz_group.list.failed' AND failure = 'NotPermitted'", uid) != [])


# ── The catalogs ────────────────────────────────────────────────────


def test_an_administrator_reads_the_catalogs(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    uid, auth = _register(per_user_client, "admin@example.com")
    _make_admin(postgres_url, "admin@example.com")
    assert _eventually(per_user_client, "/api/admin/groups", auth, 200)

    capabilities = per_user_client.get("/api/admin/capabilities", headers=auth,
                                   params={"q": "authz_", "limit": 200}).json()["items"]
    assert {c["key"] for c in capabilities} >= {
        "authz_capability:list", "authz_event:list", "authz_group:list", "authz_group:read",
    }
    events = per_user_client.get("/api/admin/events", headers=auth,
                             params={"q": "authz_group"}).json()["items"]
    by_key = {e["key"]: e for e in events}
    assert by_key["authz_group.list.succeeded"]["capability"] == "authz_group:list"
    assert not by_key["authz_group.list.succeeded"]["retired"]

    [group] = per_user_client.get("/api/admin/groups", headers=auth).json()["items"]
    assert group["name"] == "authz-admins" and group["members"] == 1
    detail = per_user_client.get(f"/api/admin/groups/{group['id']}", headers=auth).json()
    assert detail["members"] == [
        {"id": uid, "kind": "human", "email": "admin@example.com", "title": None, "owner_id": None},
    ]
    assert {c["key"] for c in detail["capabilities"]} == set(group["capabilities"])


def test_an_unknown_or_malformed_group_is_404(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    _, auth = _register(per_user_client, "admin@example.com")
    _make_admin(postgres_url, "admin@example.com")
    assert _eventually(per_user_client, "/api/admin/groups", auth, 200)
    for gid in (str(uuid.uuid4()), "not-a-uuid"):
        assert per_user_client.get(f"/api/admin/groups/{gid}", headers=auth).status_code == 404


def test_an_administrator_never_sees_another_tenants_groups(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    """Another tenant's group is not found — not forbidden, which would confirm it exists."""
    uid, auth = _register(per_user_client, "admin@example.com")
    _make_admin(postgres_url, "admin@example.com")
    tenant, elsewhere = uuid.uuid4(), uuid.uuid4()
    _sql(postgres_url, "UPDATE principals SET tenant_id = %s WHERE id = %s", tenant, uuid.UUID(uid))
    _sql(postgres_url, "UPDATE groups SET tenant_id = %s", tenant)
    other = uuid.uuid4()
    _sql(postgres_url, "INSERT INTO groups (id, name, tenant_id) VALUES (%s, 'theirs', %s)",
         other, elsewhere)

    assert wait_until(lambda: per_user_client.get(
        "/api/me/entitlements", headers=auth).json()["tenant_id"] == str(tenant))
    names = {g["name"] for g in per_user_client.get("/api/admin/groups", headers=auth).json()["items"]}
    assert names == {"authz-admins"}
    assert per_user_client.get(f"/api/admin/groups/{other}", headers=auth).status_code == 404


def test_single_fabric_mode_has_no_authorization_routes(single_settings: Settings) -> None:
    from agent.server import create_app

    with TestClient(create_app(single_settings)) as client:
        assert client.get("/api/me/entitlements").status_code == 404
