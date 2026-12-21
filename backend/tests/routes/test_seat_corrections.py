"""Corrections kept (CRADLE-DECISIONS.md #96). AP Chasing, under Alice, drafts
supplier emails, each going to Alice for approval; AP Payment Preparation prepares
payment runs up to 100. What Alice changes before approving is kept."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from agent.toolkits.adapter import AgentAdapter, ToolResult
from tests.routes.test_agent_limits import _condition
from tests.routes.test_authz_routes import _sql
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]
DRAFT = {"supplier": "acme", "text": "Where is the PO?"}
BETTER = {"supplier": "acme", "text": "Where is PO 12? Please reply by Friday."}


def _draft(org: dict[str, Any]) -> str:
    adapter: AgentAdapter = org["adapter"]
    sent: ToolResult = adapter.call(adapter.principal(org["chasing"]["agent_id"]),
                                    "send_supplier_message", dict(DRAFT))
    assert sent.error == "sent_to_owner" and sent.item_id is not None
    return sent.item_id


def _decide(c: TestClient, auth: Headers, item: str, decision: str, version: int,
            **body: Any) -> Any:
    return c.post(f"/api/inbox/{item}/decision",
                  json={"decision": decision, "version": version, **body}, headers=auth)


def _corrections(c: TestClient, auth: Headers, seat: dict[str, Any]) -> list[dict[str, Any]]:
    response = c.get(f"/api/org/agents/{seat['id']}/corrections", headers=auth)
    assert response.status_code == 200, response.text
    return response.json()["items"]  # type: ignore[no-any-return]


# ── What is kept ────────────────────────────────────────────────────


def test_an_edited_proposal_keeps_the_changed_fields_before_and_after(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item = _draft(inbox_org)
    decided = _decide(c, alice, item, "correct", 1, arguments=BETTER,
                      note="Always give the PO number and a reply-by date")
    assert decided.json()["state"] == "approved"

    [kept] = _corrections(c, alice, inbox_org["chasing"])
    assert (kept["capability"], kept["changed"]) == ("example_supplier_message:send", ["text"])
    assert (kept["before"], kept["after"]) == (DRAFT, BETTER)
    assert kept["note"] == "Always give the PO number and a reply-by date"
    assert (kept["corrected_by"], kept["teach"], kept["taught_at"]) == (
        "alice@example.com", True, None)
    detail = c.get(f"/api/inbox/{item}", headers=alice).json()
    assert detail["correction"]["changed"] == ["text"]
    assert [p["learns"] for p in detail["proposals"]] == [True, True]


def test_approving_the_agents_own_version_keeps_nothing(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item = _draft(inbox_org)
    assert _decide(c, alice, item, "approve", 1).json()["state"] == "approved"
    assert _corrections(c, alice, inbox_org["chasing"]) == []
    assert c.get(f"/api/inbox/{item}", headers=alice).json()["correction"] is None


def test_a_revision_the_person_asked_for_in_the_conversation_counts(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item = _draft(inbox_org)
    asked = c.post(f"/api/inbox/{item}/messages",
                   json={"body": "Name the PO and give them until Friday", "version_seen": 1},
                   headers=alice)
    assert asked.status_code == 201, asked.text
    adapter: AgentAdapter = inbox_org["adapter"]
    revised = adapter.call(adapter.principal(inbox_org["chasing"]["agent_id"]),
                           "reply_to_owner", {"item_id": item, "body": "Revised",
                                              "arguments": BETTER})
    assert revised.ok and revised.result["version"] == 2

    assert _decide(c, alice, item, "approve", 2).json()["state"] == "approved"
    [kept] = _corrections(c, alice, inbox_org["chasing"])
    assert (kept["changed"], kept["note"]) == (["text"], "Name the PO and give them until Friday")


def test_unticking_teach_keeps_the_correction_without_teaching_it(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item = _draft(inbox_org)
    assert _decide(c, alice, item, "correct", 1, arguments=BETTER,
                   teach=False).json()["state"] == "approved"
    [kept] = _corrections(c, alice, inbox_org["chasing"])
    assert kept["teach"] is False


def test_a_capability_whose_corrections_are_one_offs_is_never_taught(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    """Preparing a payment run declares learns=False: its amounts are this case's."""
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    assert _condition(c, alice, seat["id"], "args.total <= 100.0",
                      "Up to 100 a run").status_code == 200
    adapter: AgentAdapter = inbox_org["adapter"]
    _until(lambda: bool(adapter.principal(seat["agent_id"]).permissions  # type: ignore[union-attr]
                        .conditions_for("example_payment_run:prepare")))
    sent = adapter.call(adapter.principal(seat["agent_id"]), "prepare_payment_run",
                        {"total": 500})
    assert sent.item_id is not None
    assert _decide(c, alice, sent.item_id, "correct", 1,
                   arguments={"total": 90}).json()["state"] == "approved"
    [kept] = _corrections(c, alice, seat)
    assert (kept["changed"], kept["teach"]) == (["total"], False)


# ── Taking a lesson back ────────────────────────────────────────────


def test_a_lesson_is_withdrawn_once_and_stays_on_record(
    per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]
    _decide(c, alice, _draft(inbox_org), "correct", 1, arguments=BETTER)
    [kept] = _corrections(c, alice, seat)
    url = f"/api/org/agents/{seat['id']}/corrections/{kept['id']}/withdraw"

    assert c.post(url, headers=inbox_org["people"]["bob"]).status_code == 403
    assert c.post(url, headers=alice).json() == {"id": kept["id"], "withdrawn": True}
    assert c.post(url, headers=alice).status_code == 409
    [after] = _corrections(c, alice, seat)
    assert after["withdrawn_at"] is not None and after["changed"] == ["text"]
    assert _sql(postgres_url, "SELECT count(*) AS n FROM seat_corrections")[0]["n"] == 1
    missing = f"/api/org/agents/{seat['id']}/corrections/{'0' * 8}-0000-0000-0000-{'0' * 12}"
    assert c.post(missing + "/withdraw", headers=alice).status_code == 404


def test_only_who_manages_the_seat_reads_its_corrections(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    response = per_user_client.get(f"/api/org/agents/{inbox_org['chasing']['id']}/corrections",
                                   headers=inbox_org["people"]["bob"])
    assert response.status_code == 403
