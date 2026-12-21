"""Agent limits — a condition on a delegation, checked at the gate, with the
ledger — end to end (VIRTUAL-EMPLOYEES.md §4, CRADLE-DECISIONS.md #21, #30).

The worked example: AP Payment Preparation may prepare a run up to 25,000, and
50,000 a week. Driven through the adapter as an agent's tool calls would be.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent.authz import BeyondLimits
from agent.authz.permissions import Condition
from agent.routes import errors as route_errors
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_agent_seat_routes import _adapter, _agent, _delegate
from tests.routes.test_authz_routes import _sql
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]
LIMIT = "args.total <= 25000 && week.prepared_total + args.total <= 50000"
SENTENCE = "Up to 25,000 a run and 50,000 a week"


def _condition(c: TestClient, auth: Headers, seat: str, condition: str = LIMIT,
               description: str = SENTENCE) -> Any:
    return c.put(f"/api/org/agents/{seat}/delegations/example_payment_run:prepare/condition",
                 json={"condition": condition, "description": description}, headers=auth)


def _prepare(adapter: AgentAdapter, agent_id: str, total: float) -> Any:
    return adapter.call(adapter.principal(agent_id), "prepare_payment_run", {"total": total})


@pytest.fixture
def payments(per_user_client: TestClient, org: dict[str, Any]) -> dict[str, Any]:
    """AP Payment Preparation, delegated example_payment_run:prepare under the limit."""
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Payment Preparation")
    _delegate(c, alice, seat["id"], "example_payment_run:prepare")
    assert _condition(c, alice, seat["id"]).status_code == 200
    adapter = _adapter(c)
    _until(lambda: bool(adapter.principal(seat["agent_id"]).permissions.conditions_for(  # type: ignore[union-attr]
        "example_payment_run:prepare")))
    return {"seat": seat, "adapter": adapter}


def _week_total(url: str, seat: str) -> float:
    rows = _sql(url, "SELECT amount FROM seat_ledger WHERE seat_id = %s AND period = 'week' "
                     "AND metric = 'prepared_total'", seat)
    return float(rows[0]["amount"]) if rows else 0.0


# ── The worked example ──────────────────────────────────────────────


def test_runs_within_limits_go_ahead_and_are_counted(
    payments: dict[str, Any], postgres_url: str,
) -> None:
    adapter, seat = payments["adapter"], payments["seat"]
    assert _prepare(adapter, seat["agent_id"], 20000).ok
    assert _week_total(postgres_url, seat["id"]) == 20000

    over = _prepare(adapter, seat["agent_id"], 40000)
    assert (over.ok, over.error) == (False, "sent_to_owner")  # an inbox item now
    assert SENTENCE in str(over.detail) and over.item_id is not None

    assert _prepare(adapter, seat["agent_id"], 25000).ok        # 45,000 this week
    assert not _prepare(adapter, seat["agent_id"], 5001).ok     # within a run, over the week
    assert _prepare(adapter, seat["agent_id"], 5000).ok         # exactly 50,000
    assert not _prepare(adapter, seat["agent_id"], 1).ok
    assert _week_total(postgres_url, seat["id"]) == 50000


def test_a_failed_action_adds_nothing_to_the_ledger(
    payments: dict[str, Any], postgres_url: str,
) -> None:
    adapter, seat = payments["adapter"], payments["seat"]
    failed = _prepare(adapter, seat["agent_id"], -5)
    assert (failed.ok, failed.error) == (False, "invalid")
    assert _week_total(postgres_url, seat["id"]) == 0


def test_two_runs_at_once_cannot_both_fit_a_weekly_limit(
    payments: dict[str, Any], postgres_url: str,
) -> None:
    """The ledger rows are locked before the check, so the second call waits for
    the first and then reads its total."""
    adapter, seat = payments["adapter"], payments["seat"]
    barrier = threading.Barrier(2)
    outcomes: list[bool] = []

    def run() -> None:
        principal = adapter.principal(seat["agent_id"])
        barrier.wait()
        outcomes.append(adapter.call(principal, "prepare_payment_run", {"total": 25000}).ok)

    assert _prepare(adapter, seat["agent_id"], 10000).ok        # 40,000 left this week
    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == [False, True]
    assert _week_total(postgres_url, seat["id"]) == 35000


def test_the_seat_page_shows_the_limit_as_approved(
    per_user_client: TestClient, org: dict[str, Any], payments: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    detail = c.get(f"/api/org/agents/{payments['seat']['id']}", headers=alice).json()
    assert detail["limits"] == {"example_payment_run:prepare": {"condition": LIMIT,
                                                        "description": SENTENCE}}


# ── Setting and clearing a limit ────────────────────────────────────


def test_clearing_the_limit_lets_the_agent_act_alone_again(
    per_user_client: TestClient, org: dict[str, Any], payments: dict[str, Any],
    postgres_url: str,
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    adapter, seat = payments["adapter"], payments["seat"]
    assert not _prepare(adapter, seat["agent_id"], 90000).ok
    cleared = c.delete(f"/api/org/agents/{seat['id']}/delegations/example_payment_run:prepare/condition",
                       headers=alice)
    assert cleared.json()["condition"] is None
    _until(lambda: _prepare(adapter, seat["agent_id"], 1).ok)
    assert _prepare(adapter, seat["agent_id"], 90000).ok
    history = _sql(postgres_url, "SELECT count(*) AS n FROM delegations WHERE seat_id = %s",
                   seat["id"])
    assert history[0]["n"] == 3  # granted, limited, cleared — each change kept


@pytest.mark.parametrize(("condition", "description", "status", "reason"), [
    ("args.totl <= 25000", SENTENCE, 422, "only the capability's arguments"),
    ("week.paid <= 1", SENTENCE, 422, "ledger metrics"),
    ("args.total <=", SENTENCE, 422, "Syntax error"),
    (LIMIT, "   ", 422, "plain-language"),
])
def test_an_unusable_limit_is_refused_when_set(
    per_user_client: TestClient, org: dict[str, Any], payments: dict[str, Any],
    condition: str, description: str, status: int, reason: str,
) -> None:
    response = _condition(per_user_client, org["people"]["alice"], payments["seat"]["id"],
                          condition, description)
    assert response.status_code == status
    assert reason in response.text


def test_only_its_managers_set_an_agents_limits(
    per_user_client: TestClient, org: dict[str, Any], payments: dict[str, Any],
) -> None:
    c, seat = per_user_client, payments["seat"]["id"]
    assert _condition(c, org["people"]["bob"], seat).status_code == 403
    assert _condition(c, org["people"]["fiona"], seat).status_code == 200  # the seat above
    no_delegation = c.put(f"/api/org/agents/{seat}/delegations/example_invoice:match/condition",
                          json={"condition": "true", "description": "Always"},
                          headers=org["people"]["alice"])
    assert no_delegation.status_code == 404


# ── At the HTTP boundary ────────────────────────────────────────────


def test_beyond_limits_is_a_403_naming_the_limit() -> None:
    app = FastAPI()
    route_errors.install(app)

    @app.get("/limited")
    def limited() -> None:
        raise BeyondLimits("example_payment_run:prepare", Condition(LIMIT, SENTENCE), {"total": 1})

    response = TestClient(app).get("/limited")
    assert response.status_code == 403
    assert response.json()["limit"] == SENTENCE
