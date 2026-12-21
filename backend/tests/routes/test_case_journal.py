"""The case journal — written with the action, or not at all
(EVENT-DRIVEN-WORK.md §4, CRADLE-DECISIONS.md #32)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_agent_seat_routes import _delegate
from tests.routes.test_authz_routes import _sql
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]


@pytest.fixture
def ap(per_user_client: TestClient, inbox_org: dict[str, Any]) -> dict[str, Any]:
    """AP Payment Preparation may also read and match invoices and add them to runs."""
    alice, seat = inbox_org["people"]["alice"], inbox_org["payments"]
    _delegate(per_user_client, alice, seat["id"], "example_invoice:read", "example_invoice:match",
              "example_payment_run:add_invoice")
    adapter: AgentAdapter = inbox_org["adapter"]
    _until(lambda: "example_payment_run:add_invoice" in adapter.principal(
        seat["agent_id"]).permissions.capabilities)  # type: ignore[union-attr]
    return inbox_org


def _call(org: dict[str, Any], tool: str, **args: Any) -> Any:
    adapter: AgentAdapter = org["adapter"]
    return adapter.call(adapter.principal(org["payments"]["agent_id"]), tool, args)


def _history(url: str, case: str) -> list[dict[str, Any]]:
    return _sql(url, "SELECT case_ref, related, capability, seat_id, actor_id, actor_kind, "
                     "item_id, approval_message FROM case_journal "
                     "WHERE case_ref = %s OR %s = ANY(related) ORDER BY at", case, case)


def test_an_agents_action_on_a_case_is_journalled_as_its_seat(
    ap: dict[str, Any], postgres_url: str,
) -> None:
    assert _call(ap, "match_invoice", invoice_id="4471", purchase_order="PO-9").ok
    [entry] = _history(postgres_url, "example_invoice:4471")
    assert (entry["capability"], entry["actor_kind"], entry["seat_id"], entry["actor_id"]) == (
        "example_invoice:match", "agent", ap["payments"]["id"], ap["payments"]["agent_id"])


def test_reads_and_failed_actions_leave_no_entry(ap: dict[str, Any], postgres_url: str) -> None:
    assert _call(ap, "read_invoice", invoice_id="4471").ok
    failed = _call(ap, "match_invoice", invoice_id="4471", purchase_order="BAD")
    assert failed.error == "invalid"
    assert _history(postgres_url, "example_invoice:4471") == []
    # the failure is history about the attempt, kept where attempts are kept
    _until(lambda: any(r["outcome"] == "failed" for r in _sql(
        postgres_url, "SELECT outcome FROM audit_log WHERE capability = 'example_invoice:match'")))


def test_a_case_history_follows_it_into_the_case_it_joined(
    ap: dict[str, Any], postgres_url: str,
) -> None:
    _call(ap, "match_invoice", invoice_id="4471", purchase_order="PO-9")
    assert _call(ap, "add_invoices_to_run", run_id="R-12",
                 invoice_ids=["4471", "4472"]).ok

    history = _history(postgres_url, "example_invoice:4471")
    assert [(h["case_ref"], h["capability"]) for h in history] == [
        ("example_invoice:4471", "example_invoice:match"), ("example_payment_run:R-12", "example_payment_run:add_invoice")]
    assert history[1]["related"] == ["example_invoice:4471", "example_invoice:4472"]
    assert [h["capability"] for h in _history(postgres_url, "example_invoice:4472")] == [
        "example_payment_run:add_invoice"]


def test_an_approval_from_the_inbox_is_journalled_as_the_person(
    per_user_client: TestClient, ap: dict[str, Any], postgres_url: str,
) -> None:
    c, alice = per_user_client, ap["people"]["alice"]
    sent = _call(ap, "annotate_invoice", invoice_id="4471", note="Price rise agreed")
    assert sent.error == "sent_to_owner"
    assert _history(postgres_url, "example_invoice:4471") == []  # stopped, so nothing happened

    c.post(f"/api/inbox/{sent.item_id}/decision", json={"decision": "approve", "version": 1},
           headers=alice)
    [entry] = _history(postgres_url, "example_invoice:4471")
    me = c.get("/api/me/entitlements", headers=alice).json()
    assert (entry["actor_kind"], entry["actor_id"], entry["seat_id"], entry["item_id"]) == (
        "human", me["principal_id"], me["seat_id"], sent.item_id)
    assert entry["approval_message"] is None  # by button


def test_an_approval_by_message_records_the_message(
    per_user_client: TestClient, ap: dict[str, Any], postgres_url: str,
) -> None:
    from agent import approval_classifier

    approval_classifier.install(lambda text: "approve")
    try:
        sent = _call(ap, "annotate_invoice", invoice_id="4471", note="ok")
        said = per_user_client.post(f"/api/inbox/{sent.item_id}/messages",
                                    json={"body": "ok, go ahead", "version_seen": 1},
                                    headers=ap["people"]["alice"]).json()
    finally:
        approval_classifier.install(None)
    [entry] = _history(postgres_url, "example_invoice:4471")
    assert entry["approval_message"] == said["seq"]
    assert uuid.UUID(entry["item_id"]) == uuid.UUID(sent.item_id)
