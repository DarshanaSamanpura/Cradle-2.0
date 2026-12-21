"""An agent seat's memory instructions — set, read and cleared by whoever manages
the seat, nobody else (CRADLE-DECISIONS.md #106).

The fixture AP chart: Alice manages agent seats beneath her AP Accountant seat;
Bob manages none of them. Fiona's Finance Manager is the System Administrator, and
the Screen Assistant sits beneath it.
"""

# ruff: noqa: F811 — the fixtures imported below are the test arguments

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from agent.authz import Principal
from agent.runtime.seat_context import ScreenContext
from agent.seats.memory import NONE_AGREED, PART_MAX, describe_memory, rendered
from tests.events.conftest import wait_until
from tests.routes.test_agent_seat_routes import _agent
from tests.routes.test_authz_routes import _sql
from tests.routes.test_screen_assistant import configured, screen  # noqa: F401

PARTS = {"remember": "A vehicle's repeat complaints.",
         "never_remember": "Prices, amounts or stock.",
         "link_to": "The vehicle, by registration.",
         "look_first": "Before drafting, recall the vehicle's repeat complaints."}


def test_its_manager_sets_reads_and_clears_them(per_user_client: TestClient,
                                                org: dict[str, Any], postgres_url: str) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "Intake")
    assert c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()["memory"] is None

    url = f"/api/org/agents/{seat['id']}/memory"
    set_ = c.put(url, json={**PARTS, "remember": f"  {PARTS['remember']}  "}, headers=alice)
    assert set_.status_code == 200, set_.text
    assert set_.json() == {"id": seat["id"], "memory": PARTS}
    assert c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()["memory"] == PARTS
    listed = {s["id"]: s for s in c.get("/api/org/agents", headers=alice).json()["items"]}
    assert listed[seat["id"]]["memory"] == PARTS

    partial = c.put(url, json={"remember": "Only this."}, headers=alice).json()["memory"]
    assert partial == {"remember": "Only this.", "never_remember": "", "link_to": "",
                       "look_first": ""}
    cleared = c.put(url, json={"remember": "  "}, headers=alice)
    assert cleared.json()["memory"] is None
    assert _sql(postgres_url, "SELECT memory FROM positions WHERE id = %s",
                seat["id"])[0]["memory"] is None


def test_nobody_else_and_nothing_malformed(per_user_client: TestClient,
                                           org: dict[str, Any]) -> None:
    c, alice, bob = per_user_client, org["people"]["alice"], org["people"]["bob"]
    seat = _agent(c, alice, "Intake")
    url = f"/api/org/agents/{seat['id']}/memory"
    assert c.put(url, json=PARTS, headers=bob).status_code == 403
    assert c.put(url, json={"remember": "x" * (PART_MAX + 1)}, headers=alice).status_code == 422
    assert c.put(url, json={"remember": 3}, headers=alice).status_code == 422
    assert c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()["memory"] is None


def test_the_change_is_audited_with_the_new_parts(per_user_client: TestClient,
                                                  org: dict[str, Any],
                                                  postgres_url: str) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "Intake")
    c.put(f"/api/org/agents/{seat['id']}/memory", json=PARTS, headers=alice)

    def audited() -> list[dict[str, Any]]:
        return _sql(postgres_url, "SELECT details FROM audit_log WHERE event_key = "
                    "'org_agent.set_memory.succeeded' AND entity_id = %s", seat["id"])

    assert wait_until(lambda: audited() != [])
    assert audited()[0]["details"]["memory"] == PARTS


def test_the_screen_assistants_are_set_by_the_system_administrators_seat(
    per_user_client: TestClient, screen: dict[str, Any],
) -> None:
    c = per_user_client
    url = f"/api/org/agents/{screen['seat']}/memory"
    fiona, alice = screen["people"]["fiona"], screen["people"]["alice"]
    set_ = c.put(url, json={"remember": "Which screens people find hard."}, headers=fiona)
    assert set_.status_code == 200, set_.text
    assert c.put(url, json=PARTS, headers=alice).status_code == 403


def test_the_briefing_shows_what_the_agent_reads_and_an_edit_reaches_the_next_turn(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "Intake")

    def shown() -> str:
        briefing = c.get(f"/api/org/agents/{seat['id']}/briefing", headers=alice)
        assert briefing.status_code == 200, briefing.text
        return str(briefing.json()["memory"])

    assert shown() == NONE_AGREED == describe_memory(seat["id"])
    c.put(f"/api/org/agents/{seat['id']}/memory", json=PARTS, headers=alice)
    assert shown() == rendered(PARTS) == describe_memory(seat["id"])
    assert shown().startswith(f"**Remember**\n{PARTS['remember']}\n\n**Never remember**")


def test_the_screen_assistant_reads_its_own_on_every_turn(
    per_user_client: TestClient, screen: dict[str, Any],
) -> None:
    c, fiona = per_user_client, screen["people"]["fiona"]
    turn = ScreenContext(lambda: Principal(id="nobody", kind="agent"), list,
                         keys=("access", "memory"), seat_id=screen["seat"])
    assert turn()["memory"] == NONE_AGREED
    c.put(f"/api/org/agents/{screen['seat']}/memory", json=PARTS, headers=fiona)
    assert turn()["memory"] == rendered(PARTS)
