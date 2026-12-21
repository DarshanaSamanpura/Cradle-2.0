"""What an agent seat is waiting on, read from the database, and the briefing a
manager sees — end to end (CRADLE-DECISIONS.md #87). AP Payment Preparation and
AP Chasing work under Alice; Bob, in Payroll, manages neither."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.seats.open_loops import NOTHING, describe_open_loops
from tests.fixtures.services import ap
from tests.routes.test_authz_routes import _sql
from tests.routes.test_inbox import _ask, _decide

CASE = "example_invoice:4471"


def _briefing(c: TestClient, auth: dict[str, str], seat: str) -> Any:
    return c.get(f"/api/org/agents/{seat}/briefing", headers=auth)


def test_an_open_question_is_listed_until_it_is_answered(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    assert describe_open_loops(seat["id"]) == NOTHING
    asked = _ask(inbox_org, CASE, "Which purchase order is this for?")

    woken = describe_open_loops(seat["id"], CASE)
    assert woken.startswith(f"- This case ({CASE}): You asked your owner just now: "
                            '"No PO for invoice 4471".')
    elsewhere = describe_open_loops(seat["id"], "example_invoice:1")
    assert elsewhere.startswith(f"- {CASE}: You asked your owner")
    assert describe_open_loops(inbox_org["chasing"]["id"]) == NOTHING  # another seat's

    assert _decide(c, alice, asked["id"], "reject", note="Use PO 88.").status_code == 200
    assert describe_open_loops(seat["id"], CASE) == NOTHING


def test_outside_waits_and_schedules_are_listed(
    per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,
) -> None:
    seat = inbox_org["payments"]["id"]
    _sql(postgres_url,
         "INSERT INTO work_claims (seat_id, case_ref, claimed_by, expires_at, finished_at, "
         "waiting_on, waiting_until, waiting_reason) VALUES (%s, %s, 'run', now(), now(), "
         "'outside', now() + interval '48 hours', 'supplier to send the PO')", seat, CASE)
    _sql(postgres_url,
         "INSERT INTO work_claims (seat_id, case_ref, claimed_by, expires_at, finished_at, "
         "waiting_on, waiting_until, waiting_reason) VALUES (%s, 'example_invoice:2', 'run', "
         "now(), now(), 'outside', now() - interval '1 hour', 'over already')", seat)
    creator = _sql(postgres_url, "SELECT holder_id FROM position_holders WHERE position_id = %s",
                   seat)[0]["holder_id"]
    for instruction, deleted in (("Chase unmatched invoices", None), ("Gone", "now()")):
        _sql(postgres_url,
             "INSERT INTO schedules (id, seat_id, instruction, run_at, timezone, next_run_at, "
             f"created_by, deleted_at) VALUES (%s, %s, %s, now() + interval '1 day', 'UTC', "
             f"now() + interval '1 day', %s, {deleted or 'NULL'})",  # nosec B608 — literal
             uuid.uuid4(), seat, instruction, creator)

    text = describe_open_loops(seat)
    assert "supplier to send the PO" in text and "over already" not in text
    assert 'you scheduled "Chase unmatched invoices"; it runs' in text and "Gone" not in text


def test_a_manager_sees_the_briefing_the_agent_reads(
    per_user_client: TestClient, inbox_org: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("agent.tools.TOOLS", ap.TOOLS)  # the fixture's tools, as the project's
    c, people, seat = per_user_client, inbox_org["people"], inbox_org["payments"]["id"]
    _ask(inbox_org, CASE, "Which purchase order is this for?")

    shown = _briefing(c, people["alice"], seat)
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert set(body) == {"authority", "open_loops", "lessons", "memory"}
    assert "- prepare_payment_run: Prepare a payment run" in body["authority"]
    assert "- read_invoice" not in body["authority"]  # not delegated to this seat
    assert "Always yours: ask_owner" in body["authority"]
    assert body["open_loops"].startswith(f"- {CASE}: You asked your owner")

    assert _briefing(c, people["fiona"], seat).status_code == 200  # the seat above Alice
    assert _briefing(c, people["bob"], seat).status_code == 403    # manages another branch
    assert _briefing(c, people["alice"], str(uuid.uuid4())).status_code == 404
