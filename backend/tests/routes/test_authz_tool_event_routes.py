"""The tool catalog and one event type in full, end to end."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from agent import tools as project_tools
from agent.seed import bridges
from tests.events.conftest import wait_until
from tests.fixtures.services.employee.queries import list_employees
from tests.routes.test_authz_routes import _eventually, _make_admin, _register, _sql
from tests.routes.test_paged_admin_lists import _walk

SDK_MEMORY_TOOLS = {
    "memory_remember", "memory_think", "memory_list_concepts", "memory_learn_rule",
    "memory_forget_rule", "memory_dreams", "memory_list_conflicts", "memory_resolve_conflict",
    "memory_promote_rule", "memory_approve_rule",
}


def _admin(client: TestClient, url: str) -> dict[str, str]:
    _, auth = _register(client, "admin@example.com")
    _make_admin(url, "admin@example.com")
    assert _eventually(client, "/api/admin/tools", auth, 200)
    return auth


def _tools(client: TestClient, auth: dict[str, str]) -> dict[str, dict]:
    return {t["name"]: t for page in _walk(client, "/api/admin/tools", auth, limit=200)
            for t in page}


# ── Tools ───────────────────────────────────────────────────────────


def test_the_catalog_is_memory_tools_and_the_projects_own(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    tools = _tools(per_user_client, _admin(per_user_client, postgres_url))

    # Every SDK memory tool and Cradle's memory_anchor; anything else is the
    # project's own — none in Cradle Core, a project's tools in a project.
    sdk = SDK_MEMORY_TOOLS | {"discover_more_tools"}
    assert sdk | {"memory_anchor"} <= set(tools)
    assert all(t["source"] == "project" for n, t in tools.items() if n not in sdk)
    assert not any(n.startswith(("os_", "calc_", "network_")) for n in tools)
    assert tools["memory_remember"]["source"].startswith("hippodb-agent-sdk ")
    assert tools["memory_anchor"]["source"] == "project"


def test_a_tool_shows_what_the_model_sees(per_user_client: TestClient, postgres_url: str) -> None:
    tools = _tools(per_user_client, _admin(per_user_client, postgres_url))

    remember = tools["memory_remember"]
    assert remember["always_on"] and remember["capability"] is None
    label = next(p for p in remember["parameters"] if p["name"] == "label")
    assert label["required"] and label["type"] == "string"
    assert not tools["memory_dreams"]["always_on"]
    assert tools["discover_more_tools"]["always_on"]
    assert tools["memory_anchor"]["always_on"]


def test_a_project_tool_shows_its_capability_and_the_concepts_that_surface_it(
    per_user_client: TestClient, postgres_url: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(project_tools, "TOOLS", [
        project_tools.CustomTool(name="employee_list", description="List employees.",
                                 handler=list_employees),
        project_tools.CustomTool(name="greet", description="Say hello.",
                                 handler=lambda: "hi", always_on=True),
    ])
    monkeypatch.setattr(bridges, "BRIDGES", [
        bridges.SeedBridge(concept_label="staff directory", tool_name="employee_list",
                           weight=0.85),
    ])
    tools = _tools(per_user_client, _admin(per_user_client, postgres_url))

    assert tools["employee_list"] == {
        "name": "employee_list", "description": "List employees.", "source": "project",
        "always_on": False, "parameters": [], "capability": "example_employee:read",
        "surfaced_by": [{"concept": "staff directory", "weight": 0.85}],
    }
    assert tools["greet"]["capability"] is None and tools["greet"]["always_on"]


def test_the_tool_catalog_needs_the_capability(per_user_client: TestClient) -> None:
    _, auth = _register(per_user_client, "nobody@example.com")
    response = per_user_client.get("/api/admin/tools", headers=auth)
    assert response.status_code == 403
    assert response.json()["capability"] == "authz_tool:list"


# ── Events ──────────────────────────────────────────────────────────


def _event(client: TestClient, auth: dict[str, str], key: str) -> dict:
    response = client.get(f"/api/admin/events/{key}", headers=auth)
    assert response.status_code == 200, response.text
    return response.json()


def test_an_event_in_full(per_user_client: TestClient, postgres_url: str) -> None:
    auth = _admin(per_user_client, postgres_url)
    body = _event(per_user_client, auth, "authz_group.create.succeeded")

    assert {k: body[k] for k in ("key", "resource", "action", "outcome", "retired")} == {
        "key": "authz_group.create.succeeded", "resource": "authz_group", "action": "create",
        "outcome": "succeeded", "retired": False,
    }
    assert body["description"].endswith("— succeeded")
    assert body["source"] == {"key": "authz_group:create", "kind": "service",
                              "risk_class": "write", "retired": False}
    assert body["declaration"] == {"entity": None, "entity_from_result": "id",
                                   "audit_fields": ["name"], "preauthorizable": True,
                                   "outside": False}
    [group] = body["subscribable_by"]
    assert (group["name"], group["members"], group["restrictions"]) == ("authz-admins", 1, [])
    assert body["paired"] == ["authz_group.create.failed"]


def test_a_retired_event_has_no_declaration(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    auth = _admin(per_user_client, postgres_url)
    fid = uuid.uuid4()
    _sql(postgres_url,
         "INSERT INTO system_functions (id, key, kind, module, function, risk_class, retired_at) "
         "VALUES (%s, 'example_report:export_legacy', 'service', 'm', 'f', 'read', now())", fid)
    _sql(postgres_url,
         "INSERT INTO system_events (id, key, source_function_id, description, retired_at) "
         "VALUES (%s, 'example_report.export_legacy.failed', %s, 'Old export — failed', now())",
         uuid.uuid4(), fid)

    body = _event(per_user_client, auth, "example_report.export_legacy.failed")
    assert body["retired"] and body["source"]["retired"]
    assert body["declaration"] is None and body["subscribable_by"] == []
    assert body["paired"] == ["example_report.export_legacy.succeeded"]


def test_an_unknown_event_is_404(per_user_client: TestClient, postgres_url: str) -> None:
    auth = _admin(per_user_client, postgres_url)
    assert per_user_client.get("/api/admin/events/payroll.run.succeeded",
                               headers=auth).status_code == 404


def test_subscribers_are_only_the_callers_tenants_groups(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    auth = _admin(per_user_client, postgres_url)
    theirs = uuid.uuid4()
    _sql(postgres_url, "INSERT INTO groups (id, name, tenant_id) VALUES (%s, 'theirs', %s)",
         theirs, uuid.uuid4())
    _sql(postgres_url,
         "INSERT INTO group_functions (group_id, function_id) "
         "SELECT %s, id FROM system_functions WHERE key = 'authz_group:create'", theirs)

    assert wait_until(lambda: [g["name"] for g in _event(
        per_user_client, auth, "authz_group.create.failed")["subscribable_by"]] == ["authz-admins"])


def test_event_detail_needs_the_capability(per_user_client: TestClient) -> None:
    _, auth = _register(per_user_client, "nobody@example.com")
    response = per_user_client.get("/api/admin/events/authz_group.create.succeeded", headers=auth)
    assert response.status_code == 403
    assert response.json()["capability"] == "authz_event:read"
