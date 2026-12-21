"""Administration over HTTP — every escalation attempt refused, end to end.

Real app, real database, real triggers and cache. Permission changes reach the
cache through a notification a few milliseconds after they commit, so a check
that depends on one waits for it rather than sleeping.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _make_admin, _register, _sql

Headers = dict[str, str]


@pytest.fixture
def admin(per_user_client: TestClient, postgres_url: str) -> tuple[str, Headers]:
    uid, auth = _register(per_user_client, "admin@example.com")
    _make_admin(postgres_url, "admin@example.com")
    assert wait_until(lambda: per_user_client.get("/api/admin/groups", headers=auth)
                      .status_code == 200)
    return uid, auth


def _create(client: TestClient, auth: Headers, name: str = "editors") -> str:
    response = client.post("/api/admin/groups", json={"name": name}, headers=auth)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _grant_via_sql(url: str, principal_id: str, key: str) -> None:
    """Give a principal a business capability the way a project's own grants
    would, so escalation through it can be attempted."""
    cap, group = uuid.uuid4(), uuid.uuid4()
    _sql(url, "INSERT INTO system_functions (id, key, module, function) VALUES (%s, %s, 'm', 'f') "
              "ON CONFLICT (key) DO NOTHING", cap, key)
    _sql(url, "INSERT INTO groups (id, name) VALUES (%s, %s)", group, f"holders-of-{key}")
    _sql(url, "INSERT INTO group_functions SELECT %s, id FROM system_functions WHERE key = %s",
         group, key)
    _sql(url, "INSERT INTO principal_groups VALUES (%s, %s)", uuid.UUID(principal_id), group)


def _until(check: Callable[[], bool]) -> None:
    assert wait_until(check)


# ── The happy path ──────────────────────────────────────────────────


def test_an_administrator_builds_a_group(
    per_user_client: TestClient, admin: tuple[str, Headers],
) -> None:
    uid, auth = admin
    _, member_auth = _register(per_user_client, "member@example.com")
    member_id = per_user_client.get("/api/me/entitlements", headers=member_auth).json()[
        "principal_id"]

    gid = _create(per_user_client, auth)
    c = per_user_client
    assert c.put(f"/api/admin/groups/{gid}/capabilities/authz_group:list",
                 headers=auth).status_code == 204
    assert c.put(f"/api/admin/groups/{gid}/members/{member_id}", headers=auth).status_code == 204
    _until(lambda: c.get("/api/admin/groups", headers=member_auth).status_code == 200)

    assert c.patch(f"/api/admin/groups/{gid}", json={"name": "readers"},
                   headers=auth).json()["name"] == "readers"
    assert c.delete(f"/api/admin/groups/{gid}/members/{member_id}",
                    headers=auth).status_code == 204
    assert c.delete(f"/api/admin/groups/{gid}/capabilities/authz_group:list",
                    headers=auth).status_code == 204
    assert c.delete(f"/api/admin/groups/{gid}", headers=auth).status_code == 204
    assert c.get(f"/api/admin/groups/{gid}", headers=auth).status_code == 404


def test_a_duplicate_group_name_is_409(
    per_user_client: TestClient, admin: tuple[str, Headers],
) -> None:
    _, auth = admin
    _create(per_user_client, auth, "twins")
    response = per_user_client.post("/api/admin/groups", json={"name": "twins"}, headers=auth)
    assert response.status_code == 409


def test_writes_need_their_capability(per_user_client: TestClient) -> None:
    _, auth = _register(per_user_client, "nobody@example.com")
    response = per_user_client.post("/api/admin/groups", json={"name": "x"}, headers=auth)
    assert response.json() == {"detail": "not permitted", "capability": "authz_group:create"}


# ── Escalation through capabilities ─────────────────────────────────


def test_granting_a_capability_you_do_not_hold_is_refused(
    per_user_client: TestClient, admin: tuple[str, Headers], postgres_url: str,
) -> None:
    _, auth = admin
    _sql(postgres_url, "INSERT INTO system_functions (id, key, module, function) "
                       "VALUES (gen_random_uuid(), 'payroll:run', 'm', 'f')")
    gid = _create(per_user_client, auth)
    response = per_user_client.put(f"/api/admin/groups/{gid}/capabilities/payroll:run",
                                   headers=auth)
    assert response.status_code == 403
    assert "you do not hold: payroll:run" in response.json()["detail"]


def test_a_retired_capability_cannot_be_granted(
    per_user_client: TestClient, admin: tuple[str, Headers], postgres_url: str,
) -> None:
    _, auth = admin
    _sql(postgres_url, "INSERT INTO system_functions (id, key, module, function, retired_at) "
                       "VALUES (gen_random_uuid(), 'old:thing', 'm', 'f', now())")
    gid = _create(per_user_client, auth)
    response = per_user_client.put(f"/api/admin/groups/{gid}/capabilities/old:thing",
                                   headers=auth)
    assert response.status_code == 403 and "retired" in response.json()["detail"]


def test_an_unknown_capability_is_404(
    per_user_client: TestClient, admin: tuple[str, Headers],
) -> None:
    _, auth = admin
    gid = _create(per_user_client, auth)
    assert per_user_client.put(f"/api/admin/groups/{gid}/capabilities/no:such",
                               headers=auth).status_code == 404


def test_joining_a_group_that_grants_more_than_you_hold_is_refused(
    per_user_client: TestClient, admin: tuple[str, Headers], postgres_url: str,
) -> None:
    """Membership must not be the escalation route granting is closed as."""
    uid, auth = admin
    gid = _create(per_user_client, auth, "powerful")
    _sql(postgres_url, "INSERT INTO system_functions (id, key, module, function) "
                       "VALUES (gen_random_uuid(), 'payroll:run', 'm', 'f')")
    _sql(postgres_url, "INSERT INTO group_functions SELECT %s, id FROM system_functions "
                       "WHERE key = 'payroll:run'", uuid.UUID(gid))
    response = per_user_client.put(f"/api/admin/groups/{gid}/members/{uid}", headers=auth)
    assert response.status_code == 403 and "payroll:run" in response.json()["detail"]


# ── Escalation through restrictions ─────────────────────────────────


@pytest.fixture
def restricted_admin(
    per_user_client: TestClient, admin: tuple[str, Headers], postgres_url: str,
) -> tuple[str, Headers]:
    """An administrator who may read employees but has salary hidden."""
    uid, auth = admin
    _grant_via_sql(postgres_url, uid, "example_employee:read")
    _sql(postgres_url, "INSERT INTO data_restrictions (id, scope, target_id, resource, "
                       "denied_columns) VALUES (gen_random_uuid(), 'principal', %s, 'example_employee', "
                       "'[\"salary\"]')", uuid.UUID(uid))
    _until(lambda: per_user_client.get("/api/me/entitlements", headers=auth).json()
           ["denied_columns"] == {"example_employee": ["salary"]})
    return uid, auth


def test_a_restricted_admin_adds_a_member_restricted_like_them(
    per_user_client: TestClient, restricted_admin: tuple[str, Headers], postgres_url: str,
) -> None:
    """CRADLE-DECISIONS.md #81: the member's own restrictions narrow what the group
    gives them, so an unrestricted group is within reach for a member as hidden."""
    c, (_, auth) = per_user_client, restricted_admin
    [group] = _sql(postgres_url, "SELECT id FROM groups WHERE name = %s",
                   "holders-of-example_employee:read")
    hidden, _ = _register(c, "hidden@example.com")
    shown, _ = _register(c, "shown@example.com")
    _sql(postgres_url, "INSERT INTO data_restrictions (id, scope, target_id, resource, "
                       "denied_columns) VALUES (gen_random_uuid(), 'principal', %s, "
                       "'example_employee', '[\"salary\"]')", uuid.UUID(hidden))

    assert c.put(f"/api/admin/groups/{group['id']}/members/{hidden}",
                 headers=auth).status_code == 204
    refused = c.put(f"/api/admin/groups/{group['id']}/members/{shown}", headers=auth)
    assert refused.status_code == 403
    assert "salary" in refused.json()["detail"]


def test_granting_into_an_unrestricted_group_is_refused_for_a_restricted_admin(
    per_user_client: TestClient, restricted_admin: tuple[str, Headers],
) -> None:
    """Grants compose least-restrictively: this would show salary without adding
    a single capability to anyone's list."""
    _, auth = restricted_admin
    gid = _create(per_user_client, auth)
    response = per_user_client.put(f"/api/admin/groups/{gid}/capabilities/example_employee:read",
                                   headers=auth)
    assert response.status_code == 403
    assert "shows example_employee columns hidden from you: salary" in response.json()["detail"]


def test_the_same_grant_succeeds_once_the_group_hides_as_much(
    per_user_client: TestClient, restricted_admin: tuple[str, Headers],
) -> None:
    _, auth = restricted_admin
    gid = _create(per_user_client, auth)
    restriction = per_user_client.post("/api/admin/restrictions", headers=auth, json={
        "scope": "group", "target_id": gid, "resource": "example_employee",
        "denied_columns": ["salary"],
    })
    assert restriction.status_code == 201, restriction.text
    assert per_user_client.put(f"/api/admin/groups/{gid}/capabilities/example_employee:read",
                               headers=auth).status_code == 204

    # ...and lifting that group restriction again is refused: it would reopen salary.
    lift = per_user_client.delete(f"/api/admin/restrictions/{restriction.json()['id']}",
                                  headers=auth)
    assert lift.status_code == 403 and "salary" in lift.json()["detail"]


def test_nobody_lifts_a_restriction_they_are_under(
    per_user_client: TestClient, restricted_admin: tuple[str, Headers], postgres_url: str,
) -> None:
    uid, auth = restricted_admin
    [row] = _sql(postgres_url, "SELECT id FROM data_restrictions WHERE target_id = %s",
                 uuid.UUID(uid))
    response = per_user_client.delete(f"/api/admin/restrictions/{row['id']}", headers=auth)
    assert response.status_code == 403
    assert "restricted on it yourself" in response.json()["detail"]


def test_an_unrestricted_admin_may_lift_a_principal_restriction(
    per_user_client: TestClient, admin: tuple[str, Headers],
) -> None:
    _, auth = admin
    other_id, _ = _register(per_user_client, "other@example.com")
    created = per_user_client.post("/api/admin/restrictions", headers=auth, json={
        "scope": "principal", "target_id": other_id, "resource": "example_employee",
        "row_predicate": {"field": "department", "op": "eq", "value": "finance"},
    })
    assert created.status_code == 201
    assert per_user_client.delete(f"/api/admin/restrictions/{created.json()['id']}",
                                  headers=auth).status_code == 204


# ── Validation, tenancy, agents, audit ──────────────────────────────


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"resource": "example_employee", "row_predicate": {"field": "x", "op": "like", "value": 1}},
         "unknown predicate operator"),
        ({"resource": "example_employee", "row_predicate": {"field": "x; drop", "op": "eq", "value": 1}},
         "not a plain column name"),
        ({"resource": "example_employee", "row_predicate": {"field": "x", "op": "in", "value": [1, 2.5]}},
         "one type"),
        ({"resource": "Employee!", "denied_columns": ["salary"]}, "not a plain resource name"),
        ({"resource": "example_employee", "denied_columns": ["sal ary"]}, "not plain column names"),
        ({"resource": "example_employee"}, "must deny columns, filter rows, or both"),
    ],
)
def test_an_invalid_restriction_is_422_with_the_reason(
    per_user_client: TestClient, admin: tuple[str, Headers], body: dict, reason: str,
) -> None:
    uid, auth = admin
    response = per_user_client.post("/api/admin/restrictions", headers=auth,
                                    json={"scope": "principal", "target_id": uid, **body})
    assert response.status_code == 422 and reason in response.json()["detail"]


def test_another_tenants_group_and_principal_are_not_found(
    per_user_client: TestClient, admin: tuple[str, Headers], postgres_url: str,
) -> None:
    _, auth = admin
    elsewhere = uuid.uuid4()
    theirs = uuid.uuid4()
    _sql(postgres_url, "INSERT INTO groups (id, name, tenant_id) VALUES (%s, 'theirs', %s)",
         theirs, elsewhere)
    outsider_id, _ = _register(per_user_client, "outsider@example.com")
    _sql(postgres_url, "UPDATE principals SET tenant_id = %s WHERE id = %s",
         elsewhere, uuid.UUID(outsider_id))
    mine = _create(per_user_client, auth)

    c = per_user_client
    assert c.delete(f"/api/admin/groups/{theirs}", headers=auth).status_code == 404
    _until(lambda: c.put(f"/api/admin/groups/{mine}/members/{outsider_id}",
                         headers=auth).status_code == 404)


def test_only_a_human_administers(
    per_user_client: TestClient, admin: tuple[str, Headers], postgres_url: str,
) -> None:
    uid, auth = admin
    _sql(postgres_url, "UPDATE principals SET kind = 'agent' WHERE id = %s", uuid.UUID(uid))
    _until(lambda: per_user_client.get("/api/me/entitlements", headers=auth)
           .json()["kind"] == "agent")
    response = per_user_client.post("/api/admin/groups", json={"name": "x"}, headers=auth)
    assert response.status_code == 403 and "human" in response.json()["detail"]


def test_a_refused_escalation_is_audited(
    per_user_client: TestClient, admin: tuple[str, Headers], postgres_url: str,
) -> None:
    uid, auth = admin
    _sql(postgres_url, "INSERT INTO system_functions (id, key, module, function) "
                       "VALUES (gen_random_uuid(), 'payroll:run', 'm', 'f')")
    gid = _create(per_user_client, auth)
    per_user_client.put(f"/api/admin/groups/{gid}/capabilities/payroll:run", headers=auth)
    _until(lambda: _sql(
        postgres_url, "SELECT 1 FROM audit_log WHERE actor_id = %s AND "
        "event_key = 'authz_grant.add.failed' AND failure = 'Refused' AND entity_id = %s",
        uid, gid) != [])
