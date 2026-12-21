"""Deadlines, escalation and vacancies — end to end (INBOX.md §6, §7).

The escalation job is called directly with a time in the future, rather than
waiting for the runner's thread or the 48-hour default.
"""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from agent.services.inbox._deadlines import escalate_overdue
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_authz_routes import _register, _sql
from tests.routes.test_org_chart_routes import _appoint, _me, _until

Headers = dict[str, str]
LATER = datetime.now(UTC) + timedelta(days=30)


def _release(org: dict[str, Any], run: str = "RUN-1") -> str:
    adapter: AgentAdapter = org["adapter"]
    sent = adapter.call(adapter.principal(org["payments"]["agent_id"]), "release_payment_run",
                        {"run_id": run})
    assert sent.error == "sent_to_owner"
    return str(sent.item_id)


def _ids(c: TestClient, auth: Headers) -> list[str]:
    return [i["id"] for i in c.get("/api/inbox", headers=auth).json()["items"]]


def _kinds(c: TestClient, auth: Headers) -> list[str]:
    return sorted(i["kind"] for i in c.get("/api/inbox", headers=auth).json()["items"])


# ── Deadlines ───────────────────────────────────────────────────────


def test_an_undecided_item_moves_up_then_is_marked_overdue_once(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice, fiona = (per_user_client, inbox_org["people"]["alice"],
                       inbox_org["people"]["fiona"])
    item = _release(inbox_org)
    assert escalate_overdue() == 0  # not due yet

    assert escalate_overdue(now=LATER) == 1
    assert (_ids(c, alice), _ids(c, fiona)) == ([], [item])
    detail = c.get(f"/api/inbox/{item}", headers=fiona).json()
    assert "moved to the seat above" in detail["messages"][-1]["body"]
    assert detail["deadline"] > datetime.now(UTC).isoformat()  # restarted

    assert escalate_overdue(now=LATER) == 1  # at the top: overdue
    assert escalate_overdue(now=LATER) == 0  # and said only once
    assert "overdue" in c.get(f"/api/inbox/{item}", headers=fiona).json()["messages"][-1]["body"]


def test_two_runners_never_escalate_the_same_item_twice(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    item = _release(inbox_org)
    barrier, moved = threading.Barrier(2), []

    def run() -> None:
        barrier.wait()
        moved.append(escalate_overdue(now=LATER))

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sum(moved) == 1
    detail = per_user_client.get(f"/api/inbox/{item}",
                                 headers=inbox_org["people"]["fiona"]).json()
    assert sum("moved to the seat above" in m["body"] for m in detail["messages"]) == 1


def test_the_manager_sets_an_agent_seats_deadline(
    per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]["id"]
    assert c.put(f"/api/org/agents/{seat}/deadline", json={"hours": 2},
                 headers=alice).status_code == 200
    assert c.put(f"/api/org/agents/{seat}/deadline", json={"hours": 0},
                 headers=alice).status_code == 403
    assert c.put(f"/api/org/agents/{seat}/deadline", json={"hours": 2},
                 headers=inbox_org["people"]["bob"]).status_code == 403
    item = _release(inbox_org)
    hours = _sql(postgres_url, "SELECT extract(epoch FROM deadline - created_at) / 3600 AS h "
                               "FROM inbox_items WHERE id = %s", uuid.UUID(item))[0]["h"]
    assert round(float(hours)) == 2


# ── Vacancies ───────────────────────────────────────────────────────


def _vacate_ap(c: TestClient, org: dict[str, Any]) -> str:
    alice_id = _me(c, org["people"]["alice"]).json()["principal_id"]
    ended = c.delete(f"/api/org/positions/{org['seats']['ap']}/holders/{alice_id}",
                     headers=org["admin"])
    assert ended.status_code == 204, ended.text
    return alice_id


def test_a_vacant_seats_items_reach_the_next_occupied_seat_up(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, fiona = per_user_client, inbox_org["people"]["fiona"]
    item = _release(inbox_org)
    _vacate_ap(c, inbox_org)

    assert item in _ids(c, fiona)              # covered while AP is vacant
    assert "vacancy" in _kinds(c, fiona)        # and announced, once
    rejected = c.post(f"/api/inbox/{item}/decision", json={"decision": "reject",
                      "note": "Hold until the new accountant starts"}, headers=fiona)
    assert rejected.json()["state"] == "rejected"


def test_the_vacancy_is_announced_once_naming_the_agents(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, fiona = per_user_client, inbox_org["people"]["fiona"]
    _vacate_ap(c, inbox_org)
    [vacancy] = [i for i in c.get("/api/inbox", headers=fiona).json()["items"] if i["kind"] == "vacancy"]
    assert vacancy["title"] == "AP Accountant is vacant"
    opening = c.get(f"/api/inbox/{vacancy['id']}", headers=fiona).json()["messages"][0]["body"]
    assert "AP Chasing" in opening and "AP Payment Preparation" in opening


def test_filling_the_seat_closes_the_announcement_and_returns_its_items(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, fiona, admin = per_user_client, inbox_org["people"]["fiona"], inbox_org["admin"]
    item = _release(inbox_org)
    _vacate_ap(c, inbox_org)
    carol_id, carol = _register(c, "carol@example.com")
    _appoint(c, admin, inbox_org["seats"]["ap"], carol_id)
    _until(lambda: _me(c, carol).json().get("seat_id") == inbox_org["seats"]["ap"])

    assert _ids(c, carol) == [item]
    assert _kinds(c, fiona) == []


def test_a_retired_seats_items_go_to_the_seat_above(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    """Bob's Payroll seat raised an item through its own agent; the agent seat is
    retired, then Payroll itself, and the item lands with the Finance Manager."""
    c, bob, admin = per_user_client, inbox_org["people"]["bob"], inbox_org["admin"]
    from tests.routes.test_agent_seat_routes import _agent

    clerk = _agent(c, bob, "Payroll Clerk")
    adapter: AgentAdapter = inbox_org["adapter"]
    asked = adapter.call(adapter.principal(clerk["agent_id"]), "ask_owner",
                         {"title": "Overtime query", "question": "Pay the overtime?"})
    assert asked.ok
    [item] = _ids(c, bob)
    assert c.delete(f"/api/org/agents/{clerk['id']}", headers=bob).status_code == 204
    assert c.delete(f"/api/org/positions/{inbox_org['seats']['payroll']}",
                    headers=admin).status_code == 204
    assert item in _ids(c, inbox_org["people"]["fiona"])
