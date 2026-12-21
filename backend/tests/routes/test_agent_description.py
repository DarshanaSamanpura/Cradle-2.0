"""An agent seat's job description — set at creation, changed by its manager, offered
by the setup assistant (CRADLE-DECISIONS.md #66; the pilot's F27).

The fixture AP chart: Alice manages agent seats beneath her AP Accountant seat;
Bob manages none of them.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from agent.seats.profile import seat_profile
from tests.routes.test_agent_seat_routes import _agent
from tests.routes.test_authz_routes import _sql
from tests.routes.test_setup_assistant import Scripted, _proposal, assistant  # noqa: F401

JOB = "Order parts when a job needs them; ask before sending a purchase order."


def test_an_agent_seat_is_created_with_its_job(per_user_client: TestClient,
                                                org: dict[str, Any]) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    created = c.post("/api/org/agents", json={"title": "Parts", "description": f"  {JOB}  "},
                     headers=alice)
    assert created.status_code == 201, created.text
    assert created.json()["description"] == JOB  # trimmed
    seat = created.json()["id"]
    assert c.get(f"/api/org/agents/{seat}", headers=alice).json()["description"] == JOB
    listed = {s["id"]: s for s in c.get("/api/org/agents", headers=alice).json()["items"]}
    assert listed[seat]["description"] == JOB
    profile = seat_profile(seat)
    assert profile is not None and profile.job == JOB  # what the seat's model is told

    bare = c.post("/api/org/agents", json={"title": "Helper"}, headers=alice).json()
    assert bare["description"] is None


def test_its_manager_changes_it_and_nobody_else(per_user_client: TestClient,
                                                org: dict[str, Any], postgres_url: str) -> None:
    c, alice, bob = per_user_client, org["people"]["alice"], org["people"]["bob"]
    seat = _agent(c, alice, "Parts")
    url = f"/api/org/agents/{seat['id']}/description"
    changed = c.put(url, json={"description": JOB}, headers=alice)
    assert changed.status_code == 200, changed.text
    assert changed.json() == {"id": seat["id"], "description": JOB}
    assert seat_profile(seat["id"]).job == JOB  # type: ignore[union-attr]

    assert c.put(url, json={"description": "Do anything"}, headers=bob).status_code == 403
    assert c.put(url, json={"description": "x" * 4001}, headers=alice).status_code == 422
    cleared = c.put(url, json={"description": "   "}, headers=alice)
    assert cleared.json()["description"] is None
    assert _sql(postgres_url, "SELECT description FROM positions WHERE id = %s",
                seat["id"])[0]["description"] is None


def test_the_change_is_audited_with_the_new_text(per_user_client: TestClient,
                                                 org: dict[str, Any], postgres_url: str) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "Parts")
    c.put(f"/api/org/agents/{seat['id']}/description", json={"description": JOB}, headers=alice)
    from tests.events.conftest import wait_until

    def audited() -> list[dict[str, Any]]:
        return _sql(postgres_url, "SELECT details FROM audit_log WHERE event_key = "
                    "'org_agent.set_description.succeeded' AND entity_id = %s", seat["id"])

    assert wait_until(lambda: audited() != [])
    assert audited()[0]["details"]["description"] == JOB


def test_the_setup_assistant_may_offer_a_new_job(per_user_client: TestClient,
                                                 inbox_org: dict[str, Any],
                                                 assistant: Scripted) -> None:  # noqa: F811
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]["id"]
    body = _proposal(c, alice, seat, assistant, {"kind": "describe", "description": f" {JOB} "})
    assert body["proposal"] == {"kind": "describe", "description": JOB}
    context = assistant.seen[-1][0]
    assert context.description == ""  # what it stands at now

    c.put(f"/api/org/agents/{seat}/description", json={"description": JOB}, headers=alice)
    same = _proposal(c, alice, seat, assistant, {"kind": "describe", "description": JOB})
    assert same["proposal"] is None and "already" in same["text"]
    assert assistant.seen[-1][0].description == JOB
    empty = _proposal(c, alice, seat, assistant, {"kind": "describe", "description": " "})
    assert empty["proposal"] is None and "needs the text" in empty["text"]
