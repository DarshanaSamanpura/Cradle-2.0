"""One capability in full — GET /api/admin/capabilities/{key} — end to end."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _eventually, _make_admin, _register, _sql


def _admin(client: TestClient, url: str) -> dict[str, str]:
    _, auth = _register(client, "admin@example.com")
    _make_admin(url, "admin@example.com")
    assert _eventually(client, "/api/admin/capabilities/authz_group:create", auth, 200)
    return auth


def _detail(client: TestClient, auth: dict[str, str], key: str) -> dict:
    response = client.get(f"/api/admin/capabilities/{key}", headers=auth)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_capability_in_full(per_user_client: TestClient, postgres_url: str) -> None:
    auth = _admin(per_user_client, postgres_url)
    body = _detail(per_user_client, auth, "authz_group:create")

    assert {k: body[k] for k in ("key", "resource", "action", "kind", "module", "function",
                                 "risk_class", "retired_at")} == {
        "key": "authz_group:create", "resource": "authz_group", "action": "create",
        "kind": "service", "module": "agent.services.authz_admin.groups",
        "function": "create_group", "risk_class": "write", "retired_at": None,
    }
    assert body["description"] == "Create an empty group in the caller's tenant."
    assert body["declaration"] == {"entity": None, "entity_from_result": "id",
                                   "audit_fields": ["name"], "preauthorizable": True,
                                   "outside": False}
    assert [e["key"] for e in body["events"]] == [
        "authz_group.create.failed", "authz_group.create.succeeded"]
    [group] = body["granted_by"]
    assert (group["name"], group["members"], group["restrictions"]) == ("authz-admins", 1, [])
    siblings = {s["key"] for s in body["same_resource"]}
    assert siblings >= {"authz_group:list", "authz_group:read", "authz_group:delete"}
    assert "authz_group:create" not in siblings


def test_granting_groups_show_their_restrictions_on_the_resource(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    auth = _admin(per_user_client, postgres_url)
    [admins] = _sql(postgres_url, "SELECT id FROM groups WHERE name = 'authz-admins'")
    on_resource, elsewhere = uuid.uuid4(), uuid.uuid4()
    for rid, resource in ((on_resource, "authz_group"), (elsewhere, "example_employee")):
        _sql(postgres_url,
             "INSERT INTO data_restrictions (id, scope, target_id, resource, denied_columns) "
             "VALUES (%s, 'group', %s, %s, '[\"description\"]')", rid, admins["id"], resource)

    [group] = _detail(per_user_client, auth, "authz_group:read")["granted_by"]
    assert group["restrictions"] == [{"id": str(on_resource), "denied_columns": ["description"],
                                      "row_predicate": None}]


def test_a_retired_capability_reports_when_and_no_declaration(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    auth = _admin(per_user_client, postgres_url)
    _sql(postgres_url,
         "INSERT INTO system_functions (id, key, kind, module, function, risk_class, description, "
         "retired_at) VALUES (%s, 'example_report:export_legacy', 'service', 'agent.services.reports', "
         "'export_csv', 'read', 'Old export.', '2026-08-14T00:00:00Z')", uuid.uuid4())

    body = _detail(per_user_client, auth, "example_report:export_legacy")
    assert body["retired_at"].startswith("2026-08-14")
    assert body["declaration"] is None
    assert body["granted_by"] == [] and body["same_resource"] == []


def test_an_unknown_capability_is_404(per_user_client: TestClient, postgres_url: str) -> None:
    auth = _admin(per_user_client, postgres_url)
    for key in ("payroll:run", "not-a-key"):
        response = per_user_client.get(f"/api/admin/capabilities/{key}", headers=auth)
        assert response.status_code == 404


def test_only_the_callers_tenants_groups_are_listed(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    auth = _admin(per_user_client, postgres_url)
    theirs = uuid.uuid4()
    _sql(postgres_url, "INSERT INTO groups (id, name, tenant_id) VALUES (%s, 'theirs', %s)",
         theirs, uuid.uuid4())
    _sql(postgres_url,
         "INSERT INTO group_functions (group_id, function_id) "
         "SELECT %s, id FROM system_functions WHERE key = 'authz_group:create'", theirs)

    assert wait_until(lambda: [g["name"] for g in _detail(
        per_user_client, auth, "authz_group:create")["granted_by"]] == ["authz-admins"])


def test_it_needs_the_capability(per_user_client: TestClient) -> None:
    _, auth = _register(per_user_client, "nobody@example.com")
    response = per_user_client.get("/api/admin/capabilities/authz_group:create", headers=auth)
    assert response.status_code == 403
    assert response.json()["capability"] == "authz_capability:read"
