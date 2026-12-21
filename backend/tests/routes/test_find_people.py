"""Finding a person to appoint, without the directory (CRADLE-DECISIONS.md #79; F38).

Fiona manages the Finance chart: she may appoint, and is given ``org_holder:find``,
never ``authz_principal:list``.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _register
from tests.routes.test_org_chart_routes import _appoint, _caps, _position


def test_a_manager_finds_and_appoints_a_person_and_sees_no_groups(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, admin, fiona = per_user_client, org["admin"], org["people"]["fiona"]
    assert c.get("/api/org/people", headers=fiona).status_code == 403
    assert c.put(f"/api/admin/groups/{org['groups']['root']}/capabilities/org_holder:find",
                 headers=admin).status_code == 204
    assert wait_until(lambda: "org_holder:find" in _caps(c, fiona))
    assert "authz_principal:list" not in _caps(c, fiona)
    assert c.get("/api/admin/principals", headers=fiona).status_code == 403

    carol, _ = _register(c, "carol@example.com")
    found = c.get("/api/org/people", params={"q": "CAROL"}, headers=fiona).json()
    assert found == {"items": [{"id": carol, "email": "carol@example.com", "positions": []}],
                     "next_cursor": None}
    everyone = c.get("/api/org/people", params={"limit": 2}, headers=fiona).json()
    assert len(everyone["items"]) == 2 and everyone["next_cursor"]
    alice = next(p for p in c.get("/api/org/people", params={"q": "alice"},
                                  headers=fiona).json()["items"])
    assert alice["positions"] == ["AP Accountant"] and "groups" not in alice

    clerk = _position(c, fiona, "AP Clerk", org["seats"]["ap"])
    assert _appoint(c, fiona, clerk, carol).status_code == 201


def test_a_person_with_no_seat_is_told_to_act_in_one(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    refused = per_user_client.get("/api/org/people", headers=org["admin"])
    assert refused.status_code == 403
    assert "act in a seat" in refused.text
