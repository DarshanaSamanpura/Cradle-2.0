"""Pre-approval under a rule (CRADLE-DECISIONS.md #95). AP Chasing, under Alice, sends
purchase orders — an outside call on an order — and Alice pre-approves it to send
"up to 5,000, to a supplier on record" without asking. Driven through the adapter
as the agent's tool calls would be."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.toolkits.adapter import AgentAdapter, ToolResult
from tests.routes.test_authz_routes import _sql
from tests.routes.test_budgets_and_facts import _items
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]
SEND = "example_purchase_order:send"
RULE = "args.total <= 5000.0 && facts.example_supplier_on_record"
SAYS = "Up to 5,000, to a supplier on record"


def _rule(c: TestClient, auth: Headers, seat: str, when: str | None = RULE,
          description: str | None = SAYS, preauthorized: bool = True) -> Any:
    return c.put(f"/api/org/agents/{seat}/delegations/{SEND}/preauthorized",
                 json={"preauthorized": preauthorized, "when": when,
                       "when_description": description}, headers=auth)


def _send(org: dict[str, Any], order: str, supplier: str = "acme",
          total: float = 1000) -> ToolResult:
    adapter: AgentAdapter = org["adapter"]
    return adapter.call(adapter.principal(org["chasing"]["agent_id"]), "send_purchase_order",
                        {"order_id": order, "supplier": supplier, "total": total})


def _uses(url: str) -> list[dict[str, Any]]:
    return _sql(url, "SELECT pc.case_ref, d.preauthorized_when_description AS rule "
                     "FROM preapproved_calls pc JOIN delegations d ON d.id = pc.delegation_id "
                     "ORDER BY pc.at")


def _rule_live(org: dict[str, Any], description: str = SAYS) -> None:
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: (r := adapter.principal(org["chasing"]["agent_id"]).permissions  # type: ignore[union-attr]
                    .rules.get(SEND)) is not None and r.condition.description == description)


@pytest.fixture
def org(per_user_client: TestClient, inbox_org: dict[str, Any]) -> dict[str, Any]:
    c, admin, alice = per_user_client, inbox_org["admin"], inbox_org["people"]["alice"]
    assert c.put(f"/api/admin/groups/{inbox_org['groups']['ap']}/capabilities/{SEND}",
                 headers=admin).status_code in (200, 204)
    _until(lambda: c.put(f"/api/org/agents/{inbox_org['chasing']['id']}/delegations/{SEND}",
                         headers=alice).status_code == 204)
    assert _rule(c, alice, inbox_org["chasing"]["id"]).status_code == 200
    _rule_live(inbox_org)
    return inbox_org


# ── The rule at the gate ────────────────────────────────────────────


def test_a_call_the_rule_covers_runs_without_asking_and_says_which_rule(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    assert _send(org, "po-1").ok
    assert _items(c, alice) == []
    assert _uses(postgres_url) == [{"case_ref": "example_purchase_order:po-1", "rule": SAYS}]

    # The case view says the call ran under the rule, and who set it.
    admin = org["admin"]
    for key in ("example_purchase_order:read", "org_process:read_case"):
        c.put(f"/api/admin/groups/{org['groups']['ap']}/capabilities/{key}", headers=admin)
    _until(lambda: c.get("/api/process/cases/example_purchase_order:po-1",
                         headers=alice).status_code == 200)
    history = c.get("/api/process/cases/example_purchase_order:po-1", headers=alice).json()
    assert [e["preapproved_by"] for e in history["history"]] == [
        {"rule": SAYS, "set_by": "alice@example.com"}]


@pytest.mark.parametrize(("supplier", "total"), [
    ("acme", 9000),      # over the rule's amount
    ("newco", 1000),     # a supplier not on record
    ("boom", 1000),      # the fact fails: when in doubt, ask
])
def test_a_call_outside_the_rule_asks_a_person_as_before(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str, supplier: str,
    total: float,
) -> None:
    result = _send(org, "po-2", supplier, total)
    assert result.error == "sent_to_owner"
    assert f"outside its rule ({SAYS})" in (result.detail or "")
    assert [i["kind"] for i in _items(per_user_client, org["people"]["alice"])] == ["confirmation"]
    assert _uses(postgres_url) == []


def test_a_rule_never_lifts_a_limit(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["chasing"]
    limit = c.put(f"/api/org/agents/{seat['id']}/delegations/{SEND}/condition",
                  json={"condition": "args.total <= 500.0", "description": "Up to 500 an order"},
                  headers=alice)
    assert limit.status_code == 200
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: bool(adapter.principal(seat["agent_id"]).permissions  # type: ignore[union-attr]
                        .conditions_for(SEND)))
    _rule_live(org)  # the limit change kept the rule

    result = _send(org, "po-3", total=2000)  # inside the rule, beyond the limit
    assert result.error == "sent_to_owner"
    assert [i["kind"] for i in _items(c, alice)] == ["beyond_limits"]
    assert _send(org, "po-4", total=400).ok


def test_a_call_that_fails_leaves_no_rule_use(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    alice, seat = org["people"]["alice"], org["chasing"]["id"]
    assert _rule(per_user_client, alice, seat, "args.total <= 5000.0",
                 "Up to 5,000").status_code == 200
    _rule_live(org, "Up to 5,000")
    assert _send(org, "po-5").ok
    assert _send(org, "po-6", supplier="down").error == "invalid"  # ran under the rule, failed
    assert [u["case_ref"] for u in _uses(postgres_url)] == ["example_purchase_order:po-5"]


def test_changing_the_rule_versions_it_and_earlier_calls_keep_theirs(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["chasing"]["id"]
    assert _send(org, "po-7").ok
    assert _rule(c, alice, seat, "args.total <= 2000.0", "Up to 2,000").status_code == 200
    _rule_live(org, "Up to 2,000")
    assert _send(org, "po-8", supplier="newco").ok  # the new rule names no supplier
    assert [u["rule"] for u in _uses(postgres_url)] == [SAYS, "Up to 2,000"]

    assert _rule(c, alice, seat, None, None, preauthorized=False).status_code == 200
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: SEND not in adapter.principal(org["chasing"]["agent_id"])
           .permissions.preauthorized)  # type: ignore[union-attr]
    assert _send(org, "po-9").error == "sent_to_owner"


# ── Setting a rule ──────────────────────────────────────────────────


def test_a_rule_is_checked_when_it_is_set(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["chasing"]["id"]
    assert _rule(c, alice, seat, "args.totl <= 1").status_code == 422
    assert _rule(c, alice, seat, "facts.example_no_such_fact").status_code == 422
    assert _rule(c, alice, seat, RULE, None).status_code == 422
    assert _rule(c, alice, seat, RULE, SAYS, preauthorized=False).status_code == 422
    release = c.put(f"/api/org/agents/{org['payments']['id']}/delegations/"
                    "example_payment_run:release/preauthorized",
                    json={"preauthorized": True, "when": "true", "when_description": "always"},
                    headers=alice)
    assert release.status_code == 403  # irreversible: never pre-approved, by rule or not


def test_the_agent_the_seat_page_and_the_dry_run_all_name_the_rule(
    per_user_client: TestClient, org: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.fixtures.services import ap

    monkeypatch.setattr("agent.tools.TOOLS", ap.TOOLS)  # the fixture's tools, as the project's
    c, alice, seat = per_user_client, org["people"]["alice"], org["chasing"]
    briefing = c.get(f"/api/org/agents/{seat['id']}/briefing", headers=alice).json()
    assert f"Without asking when: {SAYS}. Otherwise" in briefing["authority"]

    detail = c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()
    assert detail["preauthorized"][SEND]["description"] == SAYS
    assert detail["preauthorized"][SEND]["when"] == RULE
    assert detail["preauthorized"][SEND]["set_by"] == "alice@example.com"
    assert detail["asking"][SEND] == {"risk_class": "external", "preauthorizable": True}
    assert detail["asking"]["example_supplier_message:send"] == {"risk_class": "external",
                                                                  "preauthorizable": True}

    def ask(**arguments: Any) -> dict[str, Any]:
        return c.post(f"/api/org/agents/{seat['id']}/dry-run",
                      json={"capability": SEND, "arguments": arguments},
                      headers=alice).json()  # type: ignore[no-any-return]

    inside = ask(order_id="po-10", supplier="acme", total=100)
    assert (inside["verdict"], inside["reason"]["kind"]) == ("allowed", "rule")
    assert inside["reason"]["rule"]["description"] == SAYS
    outside = ask(order_id="po-11", supplier="newco", total=100)
    assert outside["verdict"] == "needs_approval"
    assert outside["reason"]["risk"] == f"external and outside its rule ({SAYS})"

    # A sentence written with its own full stop is not given a second one.
    assert _rule(c, alice, seat["id"], RULE, SAYS + ".").status_code == 200
    _rule_live(org, SAYS + ".")
    briefing = c.get(f"/api/org/agents/{seat['id']}/briefing", headers=alice).json()
    assert f"Without asking when: {SAYS}. Otherwise" in briefing["authority"]
