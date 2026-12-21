"""The company's System Administrator, marked on the chart (CRADLE-DECISIONS.md #98):
an import marks the template's once, the mark moves and is never lost, and only
within the caller's part of the chart."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.routes.test_authz_routes import _register
from tests.routes.test_org_chart_routes import (
    ORG_CAPABILITIES,
    _appoint,
    _me,
    _position,
    _seat_group,
    _until,
)
from tests.routes.test_org_template_routes import TEMPLATE_CAPABILITIES, _import

Headers = dict[str, str]
MARK = "org_position:mark_system_administrator"


def _marked(c: TestClient, auth: Headers) -> list[str]:
    return [p["title"] for p in c.get("/api/org/chart", headers=auth).json()
            if p["system_administrator"]]


def _mark(c: TestClient, auth: Headers, position: str) -> Any:
    return c.put(f"/api/org/positions/{position}/system-administrator", headers=auth)


def test_a_second_import_leaves_the_mark_where_it_is(
    per_user_client: TestClient, admin: Headers,
) -> None:
    c = per_user_client
    assert _import(c, admin).status_code == 201  # type: ignore[attr-defined]
    chart = {p["title"]: p["id"] for p in c.get("/api/org/chart", headers=admin).json()}
    again = _import(c, admin, "hotel", attach_to=chart["Chief Executive"])
    assert again.status_code == 201, again.text  # type: ignore[attr-defined]
    assert again.json()["system_administrator"] is None  # type: ignore[attr-defined]
    assert _marked(c, admin) == ["System Administrator"]
    assert len([p for p in c.get("/api/org/chart", headers=admin).json()
                if p["title"] == "System Administrator"]) == 2


def test_the_mark_moves_and_the_marked_position_is_not_retired(
    per_user_client: TestClient, admin: Headers,
) -> None:
    c = per_user_client
    _import(c, admin)
    chart = {p["title"]: p for p in c.get("/api/org/chart", headers=admin).json()}
    sysadmin, ceo = chart["System Administrator"]["id"], chart["Chief Executive"]["id"]

    refused = c.delete(f"/api/org/positions/{sysadmin}", headers=admin)
    assert refused.status_code == 403
    assert "mark another position System Administrator first" in refused.json()["detail"]

    moved = _mark(c, admin, ceo)
    assert moved.status_code == 200, moved.text
    assert moved.json() == {"id": ceo, "system_administrator": True, "previous": sysadmin}
    assert _marked(c, admin) == ["Chief Executive"]
    assert c.delete(f"/api/org/positions/{sysadmin}", headers=admin).status_code == 204
    assert _mark(c, admin, ceo).json()["previous"] == ceo  # marking it again changes nothing


def test_an_agent_seat_is_never_the_system_administrator(
    per_user_client: TestClient, admin: Headers,
) -> None:
    c = per_user_client
    _import(c, admin)
    agent = next(p["id"] for p in c.get("/api/org/chart", headers=admin).json()
                 if p["seat_type"] == "agent")
    refused = _mark(c, admin, agent)
    assert refused.status_code == 403
    assert "that is an agent seat" in refused.json()["detail"]
    assert _marked(c, admin) == ["System Administrator"]


@pytest.fixture
def mia(per_user_client: TestClient, admin: Headers) -> tuple[Headers, dict[str, str]]:
    """Mia holds Operations Manager, beneath the root, with chart capabilities."""
    c = per_user_client
    root = _position(c, admin, "Managing Director")
    ops = _position(c, admin, "Operations Manager", root)
    team = _position(c, admin, "IT Lead", ops)
    _mark(c, admin, root)
    _seat_group(c, admin, ops, *ORG_CAPABILITIES, *TEMPLATE_CAPABILITIES, MARK)
    uid, auth = _register(c, "mia@example.com")
    _appoint(c, admin, ops, uid)
    _until(lambda: _me(c, auth).json().get("seat_id") == ops)
    return auth, {"root": root, "ops": ops, "team": team}


def test_the_mark_moves_only_within_your_part_of_the_chart(
    per_user_client: TestClient, admin: Headers, mia: tuple[Headers, dict[str, str]],
) -> None:
    c = per_user_client
    auth, seats = mia
    taken = _mark(c, auth, seats["team"])
    assert taken.status_code == 403  # the mark is on the root, above her seat
    assert "move the mark from it" in taken.json()["detail"]
    assert _mark(c, admin, seats["team"]).status_code == 200
    assert _mark(c, auth, seats["ops"]).status_code == 403  # her own box is not beneath her
    assert _marked(c, admin) == ["IT Lead"]


def test_marking_needs_the_capability(
    per_user_client: TestClient, admin: Headers,
) -> None:
    c = per_user_client
    root = _position(c, admin, "Managing Director")
    ops = _position(c, admin, "Operations Manager", root)
    team = _position(c, admin, "IT Lead", ops)
    _seat_group(c, admin, ops, *ORG_CAPABILITIES)
    uid, auth = _register(c, "nia@example.com")
    _appoint(c, admin, ops, uid)
    _until(lambda: _me(c, auth).json().get("seat_id") == ops)
    assert _mark(c, auth, team).status_code == 403
    assert _marked(c, admin) == []
