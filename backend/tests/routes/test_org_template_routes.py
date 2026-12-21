"""Importing organization chart templates over HTTP — end to end."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent.org_templates import load_templates
from tests.routes.test_authz_routes import _register, _sql
from tests.routes.test_org_chart_routes import (
    ORG_CAPABILITIES,
    _appoint,
    _me,
    _position,
    _seat_group,
    _until,
)

Headers = dict[str, str]
TEMPLATE_CAPABILITIES = ("org_template:list", "org_template:read", "org_template:import")


def _import(c: TestClient, auth: Headers, key: str = "adult_care", **body: str) -> object:
    return c.post(f"/api/org/templates/{key}/import", json=body, headers=auth)


def _positions(url: str) -> int:
    return int(_sql(url, "SELECT count(*) AS n FROM positions")[0]["n"])


def test_templates_are_listed_and_read(per_user_client: TestClient, admin: Headers) -> None:
    c = per_user_client
    listed = {t["key"]: t for t in c.get("/api/org/templates", headers=admin).json()["items"]}
    assert listed["adult_care"]["positions"] == 22
    assert listed["adult_care"]["agent_seats"] == 11
    full = c.get("/api/org/templates/adult_care", headers=admin).json()
    ap = next(p for p in full["positions"] if p["key"] == "ap_matching")
    assert (ap["seat_type"], ap["pattern"]) == ("agent", "match_and_reconcile")
    assert c.get("/api/org/templates/nope", headers=admin).status_code == 404


def test_an_administrator_imports_a_whole_chart(
    per_user_client: TestClient, admin: Headers,
) -> None:
    c = per_user_client
    response = _import(c, admin)
    assert response.status_code == 201, response.text  # type: ignore[attr-defined]
    result = response.json()  # type: ignore[attr-defined]
    assert (result["template"], result["branch"], len(result["created"])) == (
        "adult_care@2", "chief_executive", 22)
    assert result["system_administrator"] == "system_administrator"
    groups = {p["key"]: p["suggested_groups"] for p in result["created"]}
    assert groups["ap_accountant"] == ["ap_staff"]

    chart = {p["title"]: p for p in c.get("/api/org/chart", headers=admin).json()}
    assert chart["Chief Executive"]["reports_to"] is None
    assert chart["AP Matching"]["seat_type"] == "agent"
    assert chart["AP Matching"]["template_ref"] == "adult_care@2:ap_matching"
    assert [t for t, p in chart.items() if p["system_administrator"]] == ["System Administrator"]
    assert chart["System Administrator"]["reports_to"] == chart["Chief Executive"]["id"]
    assert "purchase order" in chart["AP Matching"]["description"]
    assert [h["kind"] for h in chart["AP Matching"]["holders"]] == ["agent"]
    assert chart["AP Accountant"]["holders"] == []  # human seats arrive vacant


def test_a_failed_import_leaves_nothing_behind(
    per_user_client: TestClient, admin: Headers, postgres_url: str,
) -> None:
    c = per_user_client
    _position(c, admin, "Managing Director")  # the chart already has its root
    before = _positions(postgres_url)
    assert _import(c, admin).status_code == 409  # type: ignore[attr-defined]
    assert _positions(postgres_url) == before


@pytest.fixture
def fiona(per_user_client: TestClient, admin: Headers) -> tuple[Headers, dict[str, str]]:
    """Fiona holds Finance Manager, with chart, agent and template capabilities."""
    c = per_user_client
    root = _position(c, admin, "Managing Director")
    finance = _position(c, admin, "Finance Manager", root)
    payroll = _position(c, admin, "Head of People", root)
    _seat_group(c, admin, finance, *ORG_CAPABILITIES, *TEMPLATE_CAPABILITIES,
                "org_agent:create", "org_agent:read")
    uid, auth = _register(c, "fiona@example.com")
    _appoint(c, admin, finance, uid)
    _until(lambda: _me(c, auth).json().get("seat_id") == finance)
    return auth, {"root": root, "finance": finance, "people": payroll}


def test_a_manager_imports_a_branch_beneath_their_seat(
    per_user_client: TestClient, fiona: tuple[Headers, dict[str, str]],
) -> None:
    c = per_user_client
    auth, seats = fiona
    response = _import(c, auth, attach_to=seats["finance"], branch="ap_accountant")
    assert response.status_code == 201, response.text  # type: ignore[attr-defined]
    created = response.json()["created"]  # type: ignore[attr-defined]
    assert [p["title"] for p in created] == ["AP Accountant", "AP Intake", "AP Matching",
                                             "AP Chasing", "AP Payment Preparation"]

    chart = {p["title"]: p for p in c.get("/api/org/chart", headers=auth).json()}
    assert chart["AP Accountant"]["reports_to"] == seats["finance"]
    assert chart["AP Intake"]["reports_to"] == chart["AP Accountant"]["id"]
    detail = c.get(f"/api/org/agents/{chart['AP Intake']['id']}", headers=auth).json()
    assert detail["delegated"] == []  # agent seats start with nothing delegated


@pytest.mark.parametrize(("body", "status"), [
    ({}, 403),                                   # a root, but Fiona is in the chart
    ({"attach_to": "people"}, 403),              # beside her seat, not beneath it
    ({"attach_to": "finance", "branch": "nope"}, 404),
    ({"attach_to": "finance", "branch": "ap_intake"}, 201),  # a lone agent seat is fine
])
def test_import_follows_chart_reach(
    per_user_client: TestClient, fiona: tuple[Headers, dict[str, str]],
    body: dict[str, str], status: int,
) -> None:
    auth, seats = fiona
    resolved = {k: seats.get(v, v) for k, v in body.items()}
    assert _import(per_user_client, auth, **resolved).status_code == status  # type: ignore[attr-defined]


def test_importing_agent_seats_needs_org_agent_create(
    per_user_client: TestClient, admin: Headers,
) -> None:
    c = per_user_client
    root = _position(c, admin, "Managing Director")
    seat = _position(c, admin, "Finance Manager", root)
    _seat_group(c, admin, seat, *ORG_CAPABILITIES, *TEMPLATE_CAPABILITIES)
    uid, auth = _register(c, "gina@example.com")
    _appoint(c, admin, seat, uid)
    _until(lambda: _me(c, auth).json().get("seat_id") == seat)

    refused = _import(c, auth, attach_to=seat, branch="ap_accountant")
    assert refused.status_code == 403  # type: ignore[attr-defined]
    human_only = _import(c, auth, attach_to=seat, branch="deputy_manager")
    assert human_only.status_code == 201  # type: ignore[attr-defined]


@pytest.mark.parametrize("key", sorted(load_templates()))
def test_every_template_imports_as_a_whole_chart(
    per_user_client: TestClient, admin: Headers, key: str,
) -> None:
    response = _import(per_user_client, admin, key)
    assert response.status_code == 201, response.text  # type: ignore[attr-defined]
    created = response.json()["created"]  # type: ignore[attr-defined]
    assert len(created) == len(load_templates()[key].positions)
    marked = [p for p in per_user_client.get("/api/org/chart", headers=admin).json()
              if p["system_administrator"]]
    assert [p["template_ref"].split(":")[1] for p in marked] == [
        load_templates()[key].system_administrator.key]
