"""Gap reports — an agent says "this is missing" once, to its owner, counted
(CRADLE-DECISIONS.md #88). AP Payment Preparation and AP Chasing work under Alice,
who reports to Fiona; Bob, in Payroll, has an agent of his own."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import Principal
from agent.seats import claims
from agent.seats.context import working_on
from agent.seats.gaps import declare_gap
from agent.seats.open_loops import describe_open_loops
from agent.services.inbox import _deadlines
from agent.services.inbox.gaps import report_gap
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_agent_seat_routes import _agent
from tests.routes.test_authz_routes import _sql
from tests.routes.test_inbox import _decide, _items
from tests.routes.test_org_chart_routes import _until

TOPIC = "example_labour_list"
declare_gap(TOPIC, "The standard labour list: operations, hours and rates.")


def _report(org: dict[str, Any], seat: dict[str, Any], **args: Any) -> Any:
    adapter: AgentAdapter = org["adapter"]
    return adapter.call(adapter.principal(seat["agent_id"]), "report_gap",
                        {"what": "the labour list", "detail": "Cannot price brake work.",
                         **args})


def _gaps(c: TestClient, auth: dict[str, str]) -> list[dict[str, Any]]:
    return [i for i in _items(c, auth) if i["kind"] == "gap"]


def test_a_declared_gap_reaches_the_owner_once_and_is_counted(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    first = _report(inbox_org, inbox_org["payments"], topic=TOPIC)
    assert first.ok, first
    again = _report(inbox_org, inbox_org["chasing"], topic=TOPIC, detail="No rate for a skim.")

    assert again.result["id"] == first.result["id"]
    assert (again.result["already_open"], again.result["times_raised"]) == (True, 2)
    assert "Do not report it again" in again.result["note"]
    [item] = _gaps(c, alice)
    assert (item["title"], item["topic"], item["times_raised"]) == (
        "Missing: the labour list", TOPIC, 2)
    bodies = [m["body"] for m in c.get(f"/api/inbox/{item['id']}", headers=alice)
              .json()["messages"]]
    assert bodies == ["Reported by the agent", "Cannot price brake work.", "No rate for a skim."]
    loops = describe_open_loops(inbox_org["payments"]["id"])
    assert f"raised 2 times: \"Missing: the labour list\" (report id {item['id']}" in loops


def test_seats_under_different_owners_report_to_their_own(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, people = per_user_client, inbox_org["people"]
    payroll = _agent(c, people["bob"], "Payroll Checks")
    adapter: AgentAdapter = inbox_org["adapter"]
    _until(lambda: adapter.principal(payroll["agent_id"]).permissions is not None)

    assert _report(inbox_org, inbox_org["payments"], topic=TOPIC).ok
    assert _report(inbox_org, payroll, topic=TOPIC).result.get("already_open") is None

    assert [g["times_raised"] for g in _gaps(c, people["alice"])] == [1]
    assert [g["addressed_to"] for g in _gaps(c, people["bob"])] == ["Payroll"]


def test_an_unattended_gap_moves_up_and_still_collects_reports(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, people = per_user_client, inbox_org["people"]
    first = _report(inbox_org, inbox_org["payments"], topic=TOPIC).result
    assert _deadlines.escalate_overdue(now=datetime.now(UTC) + timedelta(days=30)) >= 1

    assert _gaps(c, people["alice"]) == []
    [moved] = _gaps(c, people["fiona"])
    assert moved["id"] == first["id"]
    later = _report(inbox_org, inbox_org["chasing"], topic=TOPIC).result
    assert (later["id"], later["times_raised"]) == (first["id"], 2)


def test_an_undeclared_gap_stands_alone_unless_added_to(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    one = _report(inbox_org, seat, what="supplier bank details").result
    two = _report(inbox_org, seat, what="the VAT rate").result
    assert one["id"] != two["id"]
    added = _report(inbox_org, seat, what="bank details", adds_to=one["id"]).result
    assert (added["id"], added["times_raised"]) == (one["id"], 2)

    theirs = _report(inbox_org, inbox_org["chasing"], adds_to=one["id"])
    assert (theirs.ok, theirs.error) == (False, "refused")      # not its own report
    assert _report(inbox_org, seat, adds_to="nonsense").error == "refused"
    unknown = _report(inbox_org, seat, topic="example_no_such_topic")
    assert unknown.error == "refused" and TOPIC in unknown.detail
    assert _report(inbox_org, seat, what=" ").error == "refused"
    assert len(_gaps(c, alice)) == 2


def test_a_closed_gap_lets_a_new_report_open_a_fresh_item(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    first = _report(inbox_org, inbox_org["payments"], topic=TOPIC).result
    assert _decide(c, alice, first["id"], "reject", note="Built it.").status_code == 200

    fresh = _report(inbox_org, inbox_org["payments"], topic=TOPIC).result
    assert fresh["id"] != first["id"] and fresh["times_raised"] == 1


def test_a_gap_never_parks_the_case_it_was_reported_on(
    inbox_org: dict[str, Any], postgres_url: str,
) -> None:
    """The agent reports and carries on: unlike a question, a gap leaves the case
    free to be woken again."""
    seat, case = inbox_org["payments"], "example_invoice:4471"
    assert claims.claim(seat["id"], case, "run-1", 5)
    with working_on(case):
        assert _report(inbox_org, seat, topic=TOPIC).ok
    claims.release(seat["id"], case, "run-1")

    [row] = _sql(postgres_url, "SELECT waiting_on FROM work_claims "
                 "WHERE seat_id = %s AND case_ref = %s", seat["id"], case)
    assert row["waiting_on"] is None


def test_only_an_agent_in_its_seat_reports_a_gap(inbox_org: dict[str, Any]) -> None:
    from agent.authz import NotPermitted

    person = Principal(id="00000000-0000-0000-0000-00000000000a", kind="human")
    with pytest.raises(NotPermitted):
        report_gap(person, "x", "y")
