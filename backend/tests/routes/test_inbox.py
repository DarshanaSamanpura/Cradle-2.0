"""The inbox and the risk gate — end to end (INBOX.md, CRADLE-DECISIONS.md #22, #23, #31).

The fixture AP chart: AP Payment Preparation and AP Chasing are agent seats
under Alice's AP Accountant seat; Fiona's Finance Manager seat is above it.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.services import inbox
from agent.services.errors import Refused
from agent.toolkits.adapter import AgentAdapter
from tests.routes.conftest import INBOX_CAPABILITIES
from tests.routes.test_agent_seat_routes import _adapter, _agent, _delegate
from tests.routes.test_authz_routes import _sql
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]


@pytest.fixture
def ap(inbox_org: dict[str, Any]) -> dict[str, Any]:
    return inbox_org


def _call(adapter: AgentAdapter, seat: dict[str, Any], tool: str, **args: Any) -> Any:
    return adapter.call(adapter.principal(seat["agent_id"]), tool, args)


def _items(c: TestClient, auth: Headers) -> list[dict[str, Any]]:
    response = c.get("/api/inbox", headers=auth)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _decide(c: TestClient, auth: Headers, item: str, decision: str, **body: Any) -> Any:
    return c.post(f"/api/inbox/{item}/decision", json={"decision": decision, **body},
                  headers=auth)


def _audit(url: str, capability: str) -> list[dict[str, Any]]:
    return _sql(url, "SELECT outcome, actor_id, acting_for FROM audit_log "
                     "WHERE capability = %s ORDER BY occurred_at", capability)


# ── The risk gate ───────────────────────────────────────────────────


def test_an_irreversible_call_goes_to_the_owner_with_the_exact_proposal(
    per_user_client: TestClient, ap: dict[str, Any], postgres_url: str,
) -> None:
    c, alice = per_user_client, ap["people"]["alice"]
    sent = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-42")
    assert (sent.ok, sent.error) == (False, "sent_to_owner")

    [item] = _items(c, alice)
    assert (item["id"], item["kind"], item["version"]) == (sent.item_id, "confirmation", 1)
    detail = c.get(f"/api/inbox/{item['id']}", headers=alice).json()
    assert detail["proposals"][0]["capability"] == "example_payment_run:release"
    assert detail["proposals"][0]["arguments"] == {"run_id": "RUN-42"}
    assert detail["messages"][0]["author_kind"] == "system"
    _until(lambda: any(e["capability"] == "example_payment_run:release" and e["outcome"] == "failed"
                       for e in c.get(f"/api/inbox/{item['id']}", headers=alice)
                       .json()["what_the_agent_did"]))
    assert _audit(postgres_url, "example_payment_run:release")[0]["outcome"] == "failed"


def test_an_unclassified_capability_also_asks_first(ap: dict[str, Any]) -> None:
    sent = _call(ap["adapter"], ap["payments"], "annotate_invoice", invoice_id="1", note="x")
    assert sent.error == "sent_to_owner"


def test_a_retry_reuses_the_open_item(per_user_client: TestClient, ap: dict[str, Any]) -> None:
    first = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-1")
    again = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-1")
    other = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-2")
    assert first.item_id == again.item_id != other.item_id
    assert len(_items(per_user_client, ap["people"]["alice"])) == 2


def test_external_calls_ask_first_unless_pre_authorized(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    c, alice, chasing = per_user_client, ap["people"]["alice"], ap["chasing"]
    asked = _call(ap["adapter"], chasing, "send_supplier_message", supplier="acme", text="PO?")
    assert asked.error == "sent_to_owner"

    url = f"/api/org/agents/{chasing['id']}/delegations/example_supplier_message:send/preauthorized"
    assert c.put(url, json={"preauthorized": True}, headers=alice).status_code == 200
    _until(lambda: _call(ap["adapter"], chasing, "send_supplier_message",
                         supplier="acme", text="PO?").ok)
    assert c.put(url, json={"preauthorized": True},
                 headers=ap["people"]["bob"]).status_code == 403
    release = (f"/api/org/agents/{ap['payments']['id']}/delegations/example_payment_run:release"
               "/preauthorized")
    refused = c.put(release, json={"preauthorized": True}, headers=alice)
    assert refused.status_code == 403 and "only an external" in refused.text


def test_a_pre_authorized_call_still_keeps_to_its_conditions(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    c, alice, chasing = per_user_client, ap["people"]["alice"], ap["chasing"]
    base = f"/api/org/agents/{chasing['id']}/delegations/example_supplier_message:send"
    c.put(f"{base}/condition", headers=alice, json={
        "condition": "args.supplier in ['acme', 'globex']", "description": "Suppliers on record"})
    c.put(f"{base}/preauthorized", json={"preauthorized": True}, headers=alice)
    _until(lambda: _call(ap["adapter"], chasing, "send_supplier_message",
                         supplier="acme", text="hi").ok)
    stranger = _call(ap["adapter"], chasing, "send_supplier_message", supplier="evil", text="hi")
    assert stranger.error == "sent_to_owner"
    kinds = {i["kind"] for i in _items(c, alice)}
    assert kinds == {"beyond_limits"}


# ── Deciding ────────────────────────────────────────────────────────


def test_approving_runs_the_version_seen_as_the_person(
    per_user_client: TestClient, ap: dict[str, Any], postgres_url: str,
) -> None:
    c, alice = per_user_client, ap["people"]["alice"]
    sent = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-42")
    assert _decide(c, alice, sent.item_id, "approve", version=2).status_code == 409

    approved = _decide(c, alice, sent.item_id, "approve", version=1)
    assert approved.status_code == 200, approved.text
    assert approved.json()["result"] == {"released": "RUN-42"}
    assert _decide(c, alice, sent.item_id, "approve", version=1).status_code == 409  # once

    me = c.get("/api/me/entitlements", headers=alice).json()
    _until(lambda: any(e["outcome"] == "succeeded" for e in _audit(postgres_url,
                                                                    "example_payment_run:release")))
    ran = next(e for e in _audit(postgres_url, "example_payment_run:release") if e["outcome"] == "succeeded")
    assert (ran["actor_id"], ran["acting_for"]) == (me["principal_id"], me["seat_id"])
    detail = c.get(f"/api/inbox/{sent.item_id}", headers=alice).json()
    assert detail["state"] == "approved"
    assert [x["outcome"] for x in detail["executions"]] == ["succeeded"]


def test_correcting_writes_and_runs_a_new_version(
    per_user_client: TestClient, ap: dict[str, Any], postgres_url: str,
) -> None:
    c, alice, payments = per_user_client, ap["people"]["alice"], ap["payments"]
    base = f"/api/org/agents/{payments['id']}/delegations/example_payment_run:prepare/condition"
    c.put(base, headers=alice, json={"condition": "args.total <= 25000",
                                     "description": "Up to 25,000 a run"})
    _until(lambda: _call(ap["adapter"], payments, "prepare_payment_run",
                         total=40000).error == "sent_to_owner")
    [item] = _items(c, alice)
    assert item["kind"] == "beyond_limits"

    corrected = _decide(c, alice, item["id"], "correct", version=1,
                        arguments={"total": 30000}, note="Agreed with the supplier")
    assert corrected.json() == {"id": item["id"], "state": "approved", "version": 2,
                                "result": {"prepared": 30000}}
    detail = c.get(f"/api/inbox/{item['id']}", headers=alice).json()
    assert [p["arguments"]["total"] for p in detail["proposals"]] == [40000, 30000]


@pytest.mark.parametrize(("decision", "state"), [("reject", "rejected"),
                                                 ("take_over", "taken_over")])
def test_rejecting_and_taking_over_close_the_item(
    per_user_client: TestClient, ap: dict[str, Any], decision: str, state: str,
) -> None:
    c, alice = per_user_client, ap["people"]["alice"]
    sent = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-9")
    closed = _decide(c, alice, sent.item_id, decision, note="Not this week")
    assert closed.json()["state"] == state
    assert _items(c, alice) == []
    assert "Not this week" in c.get(f"/api/inbox/{sent.item_id}",
                                    headers=alice).json()["messages"][-1]["body"]


def test_an_approval_never_borrows_authority_it_goes_up_instead(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    """Alice can no longer release payment runs herself, so approving the agent's
    proposal cannot make it happen: the item moves to the Finance Manager."""
    c, alice, fiona = per_user_client, ap["people"]["alice"], ap["people"]["fiona"]
    sent = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-7")
    c.delete(f"/api/admin/groups/{ap['groups']['ap']}/capabilities/example_payment_run:release",
             headers=ap["admin"])
    _until(lambda: "example_payment_run:release" not in c.get("/api/me/entitlements", headers=alice)
           .json()["capabilities"])

    moved = _decide(c, alice, sent.item_id, "approve", version=1)
    assert moved.json()["escalated"] is True
    assert _items(c, alice) == []
    assert [i["id"] for i in _items(c, fiona)] == [sent.item_id]


# ── Asking up ───────────────────────────────────────────────────────


def test_an_agent_asks_its_owner_and_proposes_the_call(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    c, alice = per_user_client, ap["people"]["alice"]
    asked = _call(ap["adapter"], ap["payments"], "ask_owner", title="No PO for invoice 4471",
                  question="Chase the care home?", capability="example_supplier_message:send",
                  arguments={"supplier": "care-home-3", "text": "PO for 4471?"},
                  case_ref="example_invoice:4471")
    assert asked.ok, asked
    [item] = _items(c, alice)
    assert (item["kind"], item["case_ref"]) == ("question", "example_invoice:4471")
    detail = c.get(f"/api/inbox/{item['id']}", headers=alice).json()
    assert detail["messages"][-1] == {**detail["messages"][-1], "author_kind": "agent",
                                      "body": "Chase the care home?"}
    approved = _decide(c, alice, item["id"], "approve", version=1)
    assert approved.json()["result"] == {"sent_to": "care-home-3"}


def _ask(ap: dict[str, Any], case: str | None, question: str, **args: Any) -> Any:
    asked = _call(ap["adapter"], ap["payments"], "ask_owner", title="No PO for invoice 4471",
                  question=question, **({} if case is None else {"case_ref": case}), **args)
    assert asked.ok, asked
    return asked.result


def test_asking_again_about_a_case_adds_to_the_open_question(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    """The pilot's F44: an agent woken again on a case it already asked about
    asked again, and its owner got the same question over and over (#85)."""
    c, alice = per_user_client, ap["people"]["alice"]
    first = _ask(ap, "example_invoice:4471", "Chase the care home?")
    again = _ask(ap, "example_invoice:4471", "Still no PO — chase them?",
                 capability="example_supplier_message:send",
                 arguments={"supplier": "care-home-3", "text": "PO for 4471?"})
    assert "already_open" not in first
    assert again == {"id": first["id"], "already_open": True, "note": inbox.items.ALREADY_ASKED}
    [item] = _items(c, alice)
    detail = c.get(f"/api/inbox/{item['id']}", headers=alice).json()
    asked = [m["body"] for m in detail["messages"] if m["author_kind"] == "agent"]
    assert asked == ["Chase the care home?", "Still no PO — chase them?"]
    approved = _decide(c, alice, item["id"], "approve", version=1)  # the proposal it added
    assert approved.json()["result"] == {"sent_to": "care-home-3"}

    reopened = _ask(ap, "example_invoice:4471", "A new invoice arrived without a PO.")
    assert reopened["id"] != first["id"] and "already_open" not in reopened


def test_questions_on_other_cases_or_on_no_case_stand_alone(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    c, alice = per_user_client, ap["people"]["alice"]
    ids = {_ask(ap, "example_invoice:4471", "One?")["id"],
           _ask(ap, "example_invoice:4472", "Two?")["id"],
           _ask(ap, None, "Three?")["id"], _ask(ap, None, "Four?")["id"]}
    assert len(ids) == 4 and len(_items(c, alice)) == 4


def test_only_people_decide_and_only_the_addressed_seat_sees(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    c = per_user_client
    sent = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-5")
    assert c.get(f"/api/inbox/{sent.item_id}", headers=ap["people"]["bob"]).status_code == 404
    assert _items(c, ap["people"]["fiona"]) == []
    agent = ap["adapter"].principal(ap["payments"]["agent_id"])
    with pytest.raises(Refused, match="only a person"):
        inbox.decide_item(agent.with_permissions(agent.permissions.__class__(  # type: ignore[union-attr]
            capabilities=frozenset({"inbox:decide"}))), sent.item_id, "approve", 1)


def test_a_person_with_no_seat_gets_their_buddys_items(
    per_user_client: TestClient, ap_admin: Headers,
) -> None:
    from tests.routes.conftest import AGENT_CAPABILITIES
    from tests.routes.test_authz_routes import _register
    from tests.routes.test_org_chart_routes import _caps

    c = per_user_client
    uid, dana = _register(c, "dana@example.com")
    gid = c.post("/api/admin/groups", json={"name": "buddy-owners"},
                 headers=ap_admin).json()["id"]
    for key in (*AGENT_CAPABILITIES, *INBOX_CAPABILITIES, "example_payment_run:release"):
        c.put(f"/api/admin/groups/{gid}/capabilities/{key}", headers=ap_admin)
    c.put(f"/api/admin/groups/{gid}/members/{uid}", headers=ap_admin)
    _until(lambda: "example_payment_run:release" in _caps(c, dana))

    buddy = _agent(c, dana, "Dana's Buddy")
    _delegate(c, dana, buddy["id"], "example_payment_run:release")
    adapter = _adapter(c)
    _until(lambda: _call(adapter, buddy, "release_payment_run",
                         run_id="R").error == "sent_to_owner")
    [item] = _items(c, dana)
    assert _decide(c, dana, item["id"], "approve", version=1).json()["state"] == "approved"


def test_an_open_item_stays_with_the_seat_it_was_raised_to_when_the_agent_moves(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    c, people = per_user_client, ap["people"]
    sent = _call(ap["adapter"], ap["payments"], "release_payment_run", run_id="RUN-7")
    moved = c.post(f"/api/org/agents/{ap['payments']['id']}/move",
                   json={"reports_to": ap["seats"]["payroll"]}, headers=people["fiona"])
    assert moved.status_code == 200, moved.text
    assert [i["id"] for i in _items(c, people["alice"])] == [sent.item_id]
    assert _items(c, people["bob"]) == []


def test_list_and_item_name_the_raising_seat_alike_and_all_lists_every_state(
    per_user_client: TestClient, ap: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, ap["people"]["alice"], ap["payments"]
    sent = _call(ap["adapter"], seat, "release_payment_run", run_id="RUN-8")
    [listed] = _items(c, alice)
    detail = c.get(f"/api/inbox/{sent.item_id}", headers=alice).json()
    for shown in (listed, detail):
        assert (shown["raised_by_seat"], shown["raised_by_seat_id"]) == (
            "AP Payment Preparation", seat["id"])
    assert _decide(c, alice, sent.item_id, "reject").status_code == 200
    assert _items(c, alice) == []
    every = c.get("/api/inbox", params={"state": "all"}, headers=alice).json()["items"]
    assert [(i["id"], i["state"]) for i in every] == [(sent.item_id, "rejected")]
