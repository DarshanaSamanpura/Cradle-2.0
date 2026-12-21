"""Business agents and system agents — the advisory ``layer`` on agent seats
(CRADLE-DECISIONS.md #61, #62; the pilot's F21).

The fixture AP chart: Alice manages agent seats beneath her AP Accountant seat;
Bob manages none of them.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.org_templates import TemplateError, parse
from agent.services.org_chart import templates as templates_mod
from tests.routes.test_agent_seat_routes import _agent
from tests.routes.test_authz_routes import _sql

Headers = dict[str, str]


def _create(c: TestClient, auth: Headers, title: str, layer: str | None) -> Any:
    body: dict[str, Any] = {"title": title}
    if layer is not None:
        body["layer"] = layer
    return c.post("/api/org/agents", json=body, headers=auth)


def test_an_agent_seat_is_a_business_agent_unless_marked(per_user_client: TestClient,
                                                          org: dict[str, Any]) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    business = _create(c, alice, "Customer Messages", None).json()
    system = _create(c, alice, "Operations Watch", "system")
    assert system.status_code == 201, system.text
    assert (business["layer"], system.json()["layer"]) == ("business", "system")

    listed = {s["title"]: s["layer"] for s in c.get("/api/org/agents", headers=alice).json()["items"]}
    assert listed["Customer Messages"] == "business" and listed["Operations Watch"] == "system"
    detail = c.get(f"/api/org/agents/{system.json()['id']}", headers=alice).json()
    assert detail["layer"] == "system"


def test_the_chart_and_the_process_map_show_it(per_user_client: TestClient,
                                               org: dict[str, Any]) -> None:
    c, alice, admin = per_user_client, org["people"]["alice"], org["admin"]
    watch = _create(c, alice, "Operations Watch", "system").json()
    chart = {p["id"]: p for p in c.get("/api/org/chart", headers=admin).json()}
    assert chart[watch["id"]]["layer"] == "system"
    assert all(p["layer"] == "business" for p in chart.values() if p["seat_type"] == "human")

    from tests.events.conftest import wait_until

    assert c.put(f"/api/admin/groups/{org['groups']['ap']}/capabilities/org_process:read_map",
                 headers=admin).status_code == 204
    assert wait_until(lambda: c.get("/api/process/map", headers=alice).status_code == 200)
    nodes = {n["id"]: n for n in c.get("/api/process/map", headers=alice).json()["nodes"]}
    assert nodes[watch["id"]]["layer"] == "system"


def test_its_manager_changes_it_and_nobody_else(per_user_client: TestClient,
                                                org: dict[str, Any], postgres_url: str) -> None:
    c, alice, bob = per_user_client, org["people"]["alice"], org["people"]["bob"]
    seat = _agent(c, alice, "Operations Watch")
    url = f"/api/org/agents/{seat['id']}/layer"
    changed = c.put(url, json={"layer": "system"}, headers=alice)
    assert changed.status_code == 200, changed.text
    assert changed.json() == {"id": seat["id"], "layer": "system"}
    assert c.put(url, json={"layer": "business"}, headers=bob).status_code == 403
    assert c.put(url, json={"layer": "admin"}, headers=alice).status_code == 422
    assert _sql(postgres_url, "SELECT layer FROM positions WHERE id = %s",
                seat["id"])[0]["layer"] == "system"


def test_a_human_seat_is_never_a_system_seat(per_user_client: TestClient, org: dict[str, Any],
                                             postgres_url: str) -> None:
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation):
        _sql(postgres_url, "UPDATE positions SET layer = 'system' WHERE id = %s",
             org["seats"]["ap"])


def _template(layer: str, seat_type: str = "agent") -> dict[str, Any]:
    watch: dict[str, Any] = {"key": "watch", "title": "Operations Watch",
                             "description": "Watches for stuck work.", "reports_to": "boss",
                             "seat_type": seat_type, "layer": layer}
    if seat_type == "agent":
        watch["pattern"] = "watch_and_alert"
    return {"key": "tiny", "name": "Tiny", "version": 1, "description": "A tiny chart.",
            "positions": [{"key": "boss", "title": "System Administrator",
                           "description": "Runs the system.", "reports_to": None,
                           "groups": ["admins"], "system_administrator": True}, watch]}


def test_a_template_marks_its_system_agents(per_user_client: TestClient, org: dict[str, Any],
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    tiny = parse(_template("system"), "tiny")
    assert tiny.positions[1].layer == "system"
    monkeypatch.setattr(templates_mod, "load_templates", lambda: {"tiny": tiny})
    c, alice = per_user_client, org["people"]["alice"]
    from tests.events.conftest import wait_until

    granted = c.put(f"/api/admin/groups/{org['groups']['ap']}/capabilities/org_template:import",
                    headers=org["admin"])
    assert granted.status_code == 204, granted.text
    shown = c.get("/api/org/templates/tiny", headers=org["admin"]).json()
    assert {p["key"]: p["layer"] for p in shown["positions"]}["watch"] == "system"
    def imported_ok() -> bool:
        imported_ok.response = c.post(  # type: ignore[attr-defined]
            "/api/org/templates/tiny/import", json={"attach_to": org["seats"]["ap"]},
            headers=alice)
        return imported_ok.response.status_code == 201  # type: ignore[attr-defined]

    assert wait_until(imported_ok)
    imported = imported_ok.response  # type: ignore[attr-defined]
    watch = next(p for p in imported.json()["created"] if p["key"] == "watch")
    assert c.get(f"/api/org/agents/{watch['id']}", headers=alice).json()["layer"] == "system"


@pytest.mark.parametrize(("raw", "reason"), [
    (_template("admin"), "layer must be business or system"),
    (_template("system", seat_type="human"), "only agent seats have a layer"),
])
def test_a_template_with_a_wrong_layer_is_refused(raw: dict[str, Any], reason: str) -> None:
    if raw["positions"][1]["seat_type"] == "human":
        raw["positions"][1].pop("pattern", None)
    with pytest.raises(TemplateError, match=reason):
        parse(raw, "tiny")
