"""The dry run — would an agent seat's call be allowed? — and its agreement with
the gate (CRADLE-DECISIONS.md #94). Under Alice: AP Payment Preparation may prepare
and release payment runs and annotate invoices; AP Chasing may email suppliers.

Every case asks the dry run first, then makes the real call through the adapter,
and checks the call met exactly what the dry run said."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import compute, event_rate
from agent.toolkits.adapter import AgentAdapter, ToolResult
from tests.routes.test_agent_limits import _condition
from tests.routes.test_agent_seat_routes import _delegate
from tests.routes.test_authz_routes import _sql
from tests.routes.test_budgets_and_facts import _budget, _items
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]


def _ask(c: TestClient, auth: Headers, seat: dict[str, Any], capability: str,
         **arguments: Any) -> Any:
    return c.post(f"/api/org/agents/{seat['id']}/dry-run",
                  json={"capability": capability, "arguments": arguments}, headers=auth)


def _call(org: dict[str, Any], seat: str, tool: str, **arguments: Any) -> ToolResult:
    adapter: AgentAdapter = org["adapter"]
    return adapter.call(adapter.principal(org[seat]["agent_id"]), tool, arguments)


def _verdict(c: TestClient, org: dict[str, Any], seat: str, capability: str,
             **arguments: Any) -> dict[str, Any]:
    response = _ask(c, org["people"]["alice"], org[seat], capability, **arguments)
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def _footprint(url: str, org: dict[str, Any]) -> tuple[Any, ...]:
    """Everything a call would leave: ledger rows, inbox items, run records."""
    seats = [org["payments"]["id"], org["chasing"]["id"]]
    return tuple(_sql(url, query, seats) for query in (
        "SELECT metric, period, amount FROM seat_ledger WHERE seat_id::text = ANY(%s) "
        "ORDER BY metric, period",
        "SELECT id FROM inbox_items WHERE raised_by_seat::text = ANY(%s)",
        "SELECT id FROM seat_runs WHERE seat_id::text = ANY(%s)"))


@pytest.fixture
def org(inbox_org: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield inbox_org
    compute.configure(compute.STOP)
    event_rate.configure(event_rate.Limits())


# ── Each answer, then the real call ─────────────────────────────────


def test_allowed_then_the_call_runs_and_the_dry_run_left_nothing(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    before = _footprint(postgres_url, org)
    answer = _verdict(per_user_client, org, "payments", "example_payment_run:prepare", total=100)
    assert answer == {"verdict": "allowed", "reason": None, "approver": None}
    assert _footprint(postgres_url, org) == before
    assert _call(org, "payments", "prepare_payment_run", total=100).ok


@pytest.mark.parametrize(("seat", "capability", "tool", "arguments", "risk"), [
    ("payments", "example_payment_run:release", "release_payment_run", {"run_id": "r1"},
     "irreversible"),
    ("payments", "example_invoice:annotate", "annotate_invoice",
     {"invoice_id": "i1", "note": "n"}, "unclassified"),
    ("chasing", "example_supplier_message:send", "send_supplier_message",
     {"supplier": "acme", "text": "Where is the PO?"}, "external and not pre-authorized"),
])
def test_a_call_a_person_confirms_needs_approval_by_whoever_the_item_goes_to(
    per_user_client: TestClient, org: dict[str, Any], seat: str, capability: str, tool: str,
    arguments: dict[str, Any], risk: str, postgres_url: str,
) -> None:
    before = _footprint(postgres_url, org)
    answer = _verdict(per_user_client, org, seat, capability, **arguments)
    assert _footprint(postgres_url, org) == before
    assert answer["verdict"] == "needs_approval"
    assert (answer["reason"]["kind"], answer["reason"]["risk"]) == ("risk", risk)
    assert answer["approver"] == {"seat_id": org["seats"]["ap"], "title": "AP Accountant",
                                  "holder": "alice@example.com"}
    real = _call(org, seat, tool, **arguments)
    assert real.error == "sent_to_owner"
    assert [i["kind"] for i in _items(per_user_client, org["people"]["alice"])] == ["confirmation"]


def test_beyond_a_limit_needs_approval_and_names_the_limit(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["payments"]
    assert _condition(c, alice, seat["id"], "args.total <= 25000",
                      "Up to 25,000 a run").status_code == 200
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: bool(adapter.principal(seat["agent_id"]).permissions.conditions_for(  # type: ignore[union-attr]
        "example_payment_run:prepare")))

    assert _verdict(c, org, "payments", "example_payment_run:prepare",
                    total=20000)["verdict"] == "allowed"
    answer = _verdict(c, org, "payments", "example_payment_run:prepare", total=30000)
    assert answer["verdict"] == "needs_approval"
    assert answer["reason"]["kind"] == "limit"
    assert answer["reason"]["limit"] == {"description": "Up to 25,000 a run",
                                         "expression": "args.total <= 25000"}
    assert _call(org, "payments", "prepare_payment_run", total=20000).ok
    assert _call(org, "payments", "prepare_payment_run", total=30000).error == "sent_to_owner"
    assert [i["kind"] for i in _items(c, alice)] == ["beyond_limits"]


def test_not_delegated_is_refused_as_the_call_is(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    answer = _verdict(per_user_client, org, "payments", "example_supplier_message:send",
                      supplier="acme", text="hi")
    assert (answer["verdict"], answer["reason"]["kind"]) == ("refused", "not_delegated")
    assert _call(org, "payments", "send_supplier_message", supplier="acme",
                 text="hi").error == "not_permitted"


def test_a_spent_budget_is_refused_as_the_call_is(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["payments"]
    assert _budget(c, alice, seat["id"], 1, metric="calls").status_code == 200
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: bool(adapter.principal(seat["agent_id"]).permissions.budgets))  # type: ignore[union-attr]
    assert _call(org, "payments", "prepare_payment_run", total=1).ok

    answer = _verdict(c, org, "payments", "example_payment_run:prepare", total=1)
    assert (answer["verdict"], answer["reason"]["kind"]) == ("refused", "budget")
    assert answer["reason"]["budget"] == {"metric": "calls", "period": "day", "cap": 1.0}
    assert answer["approver"] is None
    assert _call(org, "payments", "prepare_payment_run", total=1).error == "sent_to_owner"
    assert [i["kind"] for i in _items(c, alice)] == ["budget"]


def test_compute_at_its_cap_is_refused_unless_the_seat_only_measures(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["payments"]
    assert _budget(c, alice, seat["id"], 100, metric="tokens").status_code == 200
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: bool(adapter.principal(seat["agent_id"]).permissions.budgets))  # type: ignore[union-attr]
    compute.record(seat["id"], 150)

    answer = _verdict(c, org, "payments", "example_payment_run:prepare", total=1)
    assert (answer["verdict"], answer["reason"]["kind"]) == ("refused", "compute")
    assert _call(org, "payments", "prepare_payment_run", total=1).error == "sent_to_owner"

    compute.configure(compute.MEASURE)
    assert _verdict(c, org, "payments", "example_payment_run:prepare",
                    total=1)["verdict"] == "allowed"
    assert _call(org, "payments", "prepare_payment_run", total=1).ok


def test_past_the_event_limit_is_refused_and_asking_counts_nothing(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    _delegate(per_user_client, org["people"]["alice"], org["payments"]["id"],
              "example_invoice:read")
    event_rate.configure(event_rate.Limits(per_minute=1, breaker=0))
    for _ in range(3):  # asking is not a call: the one call a minute is still there
        assert _verdict(per_user_client, org, "payments", "example_payment_run:prepare",
                        total=1)["verdict"] == "allowed"
    assert _call(org, "payments", "prepare_payment_run", total=1).ok

    answer = _verdict(per_user_client, org, "payments", "example_payment_run:prepare", total=1)
    assert (answer["verdict"], answer["reason"]["kind"]) == ("refused", "rate")
    assert _call(org, "payments", "prepare_payment_run", total=1).error == "sent_to_owner"
    assert _verdict(per_user_client, org, "payments", "example_invoice:read",
                    invoice_id="i1")["verdict"] == "allowed"  # a read raises no event


def test_a_stopped_seat_is_stopped_as_the_call_is(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["payments"]
    assert c.post(f"/api/org/agents/{seat['id']}/stop", json={"reason": "checking prices"},
                  headers=alice).status_code == 200
    answer = _verdict(c, org, "payments", "example_payment_run:prepare", total=1)
    assert answer["verdict"] == "stopped"
    assert answer["reason"]["detail"] == ("this agent is stopped by "
                                          f"{answer['reason']['stop']['by']}: checking prices")
    assert answer["reason"]["stop"]["scope"] == "seat"
    assert _call(org, "payments", "prepare_payment_run", total=1).error == "stopped"


# ── The question itself ─────────────────────────────────────────────


def test_arguments_the_capability_does_not_take_are_invalid(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    alice, seat = org["people"]["alice"], org["payments"]
    assert _ask(per_user_client, alice, seat, "example_payment_run:prepare",
                amount=1).status_code == 422
    assert _ask(per_user_client, alice, seat, "example_payment_run:prepare").status_code == 422
    assert _ask(per_user_client, alice, seat, "example_nothing:here").status_code == 404


def test_only_who_manages_the_seat_may_ask(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    bob, fiona = org["people"]["bob"], org["people"]["fiona"]
    assert _ask(per_user_client, bob, org["payments"], "example_payment_run:prepare",
                total=1).status_code == 403
    assert _ask(per_user_client, fiona, org["payments"], "example_payment_run:prepare",
                total=1).status_code == 200  # the seat above Alice's manages it too
