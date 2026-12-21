"""Budgets, facts, the backlog and moved items — end to end (INBOX.md §3, §6, §8).

AP Chasing emails suppliers: each `example_supplier_message:send` adds 1 to its
`messages_sent` ledger, and the fixture declares the fact `example_supplier_on_record`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.services.inbox import _deadlines
from agent.services.inbox._budgets import raise_budget_warnings
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]
LATER = datetime.now(UTC) + timedelta(days=30)


@pytest.fixture
def chasing(per_user_client: TestClient, inbox_org: dict[str, Any]) -> dict[str, Any]:
    """AP Chasing, pre-authorized to email suppliers."""
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]
    url = f"/api/org/agents/{seat['id']}/delegations/example_supplier_message:send/preauthorized"
    assert c.put(url, json={"preauthorized": True}, headers=alice).status_code == 200
    _until(lambda: _send(inbox_org, "acme").ok)
    return inbox_org


def _send(org: dict[str, Any], supplier: str) -> Any:
    adapter: AgentAdapter = org["adapter"]
    return adapter.call(adapter.principal(org["chasing"]["agent_id"]), "send_supplier_message",
                        {"supplier": supplier, "text": "Where is the PO?"})


def _budget(c: TestClient, auth: Headers, seat: str, cap: float | None, warn_at: float = 0.8,
            metric: str = "messages_sent", period: str = "day") -> Any:
    return c.put(f"/api/org/agents/{seat}/budgets/{metric}/{period}",
                 json={"cap": cap, "warn_at": warn_at}, headers=auth)


def _items(c: TestClient, auth: Headers) -> list[dict[str, Any]]:
    return c.get("/api/inbox", headers=auth).json()["items"]


# ── Budgets ─────────────────────────────────────────────────────────


def test_a_budget_warns_once_then_stops_the_agent_until_raised(
    per_user_client: TestClient, chasing: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, chasing["people"]["alice"], chasing["chasing"]["id"]
    assert _budget(c, alice, seat, 4, warn_at=0.5).status_code == 200  # one sent already
    _until(lambda: bool(chasing["adapter"].principal(chasing["chasing"]["agent_id"])
                        .permissions.budgets))

    assert _send(chasing, "acme").ok                                   # 2 of 4
    assert raise_budget_warnings() == 1
    assert raise_budget_warnings() == 0                                 # once per period
    [warning] = _items(c, alice)
    assert (warning["kind"], warning["title"]) == (
        "budget", "AP Chasing has used 50% of its daily messages_sent budget")

    assert _send(chasing, "acme").ok and _send(chasing, "acme").ok   # 4 of 4
    stopped = _send(chasing, "acme")
    assert (stopped.ok, stopped.error) == (False, "sent_to_owner")
    assert _send(chasing, "globex").item_id == stopped.item_id         # one item, not one per call
    detail = c.get(f"/api/inbox/{stopped.item_id}", headers=alice).json()
    assert (detail["kind"], detail["proposals"]) == ("budget", [])

    assert _budget(c, alice, seat, 10).status_code == 200
    _until(lambda: _send(chasing, "acme").ok)


def test_spend_rolls_up_to_whoever_manages_the_seats(
    per_user_client: TestClient, chasing: dict[str, Any],
) -> None:
    c, seat = per_user_client, chasing["chasing"]["id"]
    _budget(c, chasing["people"]["alice"], seat, 50)
    _send(chasing, "acme")
    for person in ("alice", "fiona"):  # the AP Accountant, and the seat above her
        spend = c.get("/api/org/spend?period=day", headers=chasing["people"][person]).json()
        assert spend["totals"] == {"messages_sent": 2.0, "calls": 2.0}  # calls: #65
        [row] = spend["seats"]
        assert (row["title"], row["spent"]["messages_sent"]) == (
            "AP Chasing", {"amount": 2.0, "cap": 50.0})
    assert c.get("/api/org/spend", headers=chasing["people"]["bob"]).json()["seats"] == []
    detail = c.get(f"/api/org/agents/{seat}", headers=chasing["people"]["alice"]).json()
    assert detail["budgets"] == [{"metric": "messages_sent", "period": "day", "cap": 50.0,
                                  "warn_at": 0.8, "spent": 2.0}]


@pytest.mark.parametrize(("change", "status"), [
    ({"cap": 0}, 422), ({"period": "year"}, 422), ({"metric": "Messages"}, 422),
    ({"warn_at": 1.5}, 422), ({"who": "bob"}, 403),
])
def test_an_unusable_budget_is_refused(
    per_user_client: TestClient, chasing: dict[str, Any], change: dict[str, Any], status: int,
) -> None:
    who = chasing["people"][change.pop("who", "alice")]
    args = {"cap": 5.0, "warn_at": 0.8, "metric": "messages_sent", "period": "day", **change}
    response = _budget(per_user_client, who, chasing["chasing"]["id"], args["cap"],
                       args["warn_at"], args["metric"], args["period"])
    assert response.status_code == status


def test_removing_a_budget_lets_the_agent_work_again(
    per_user_client: TestClient, chasing: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, chasing["people"]["alice"], chasing["chasing"]["id"]
    _budget(c, alice, seat, 1)
    _until(lambda: _send(chasing, "acme").error == "sent_to_owner")
    assert _budget(c, alice, seat, None).json()["cap"] is None
    _until(lambda: _send(chasing, "acme").ok)


# ── Facts ───────────────────────────────────────────────────────────


def _condition(c: TestClient, auth: Headers, seat: str, condition: str) -> Any:
    return c.put(f"/api/org/agents/{seat}/delegations/example_supplier_message:send/condition",
                 json={"condition": condition, "description": "Suppliers on record only"},
                 headers=auth)


def test_a_condition_reads_a_fact_from_project_code(
    per_user_client: TestClient, chasing: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, chasing["people"]["alice"], chasing["chasing"]["id"]
    assert _condition(c, alice, seat, "facts.example_supplier_on_record").status_code == 200
    _until(lambda: _send(chasing, "stranger").error == "sent_to_owner")
    assert _send(chasing, "globex").ok
    assert _send(chasing, "boom").error == "sent_to_owner"  # a failing fact fails closed
    assert _condition(c, alice, seat, "facts.supplier_on_recrd").status_code == 422


# ── Escalation backlog and moved items ──────────────────────────────


def _release(org: dict[str, Any], run: str) -> str:
    adapter: AgentAdapter = org["adapter"]
    return str(adapter.call(adapter.principal(org["payments"]["agent_id"]),
                            "release_payment_run", {"run_id": run}).item_id)


def test_a_backlog_is_cleared_in_one_tick_in_short_batches(
    inbox_org: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_deadlines, "_BATCH", 2)
    for run in ("R1", "R2", "R3", "R4", "R5"):
        _release(inbox_org, run)
    assert _deadlines.escalate_overdue(now=LATER) >= 5


def test_an_item_that_moved_up_says_so_to_its_old_seat(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c = per_user_client
    item = _release(inbox_org, "R9")
    _deadlines.escalate_overdue()  # nothing due
    from agent.services.inbox._deadlines import _escalate_batch

    _escalate_batch(LATER)  # one step up, to the Finance Manager
    moved = c.get(f"/api/inbox/{item}", headers=inbox_org["people"]["alice"])
    assert moved.status_code == 409 and "moved to the seat above" in moved.text
    assert c.get(f"/api/inbox/{item}", headers=inbox_org["people"]["bob"]).status_code == 404
