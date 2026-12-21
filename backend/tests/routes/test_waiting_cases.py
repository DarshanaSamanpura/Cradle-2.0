"""A case handed to someone else is left alone until they answer (CRADLE-DECISIONS.md
#69; the pilot's F30).

AP Matching parks an invoice with no purchase order. Here it does so by asking its
owner (Alice), or by waiting on the supplier: either way the sweep must not wake it
again for that invoice every tick, raising the same request each time.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.seats import claims
from agent.seats.runtime import SeatWork, install_handler
from agent.seats.sweep import sweep
from tests.events.conftest import wait_until
from tests.fixtures.services import ap
from tests.routes._seat_flow import Script, _file
from tests.routes.test_authz_routes import _sql
from tests.routes.test_seat_runtime import swept  # noqa: F401


def _claim(url: str, case_ref: str) -> dict[str, Any]:
    rows = _sql(url, "SELECT waiting_on, waiting_item, waiting_until, waiting_reason "
                     "FROM work_claims WHERE case_ref = %s", case_ref)
    return rows[0] if rows else {}


def _open_items(url: str, case_ref: str) -> list[dict[str, Any]]:
    return _sql(url, "SELECT id, kind FROM inbox_items WHERE case_ref = %s AND state = 'open'",
                case_ref)


@pytest.fixture
def parking(script: Script) -> dict[str, Any]:
    """AP Matching, for an invoice with no purchase order, asks its owner or waits on
    the supplier — chosen by ``how`` — instead of returning quietly."""
    how: dict[str, Any] = {"park": "ask", "runs": []}

    def handler(work: SeatWork) -> None:
        title = script.titles.get(work.wake.seat_id)
        record = ap.INVOICES.get(work.wake.entity_id, {})
        if title == "AP Matching" and record.get("supplier") == "nopo":
            how["runs"].append(work.wake.case_ref)
            if how["park"] == "ask":  # no case_ref: it is the case this run was woken for
                assert work.call("ask_owner", title="No purchase order",
                                 question="Which purchase order is this invoice for?").ok
            else:
                waited = work.call("wait_for_outside_reply", hours=2,
                                   reason="asked the supplier for the purchase order")
                assert waited.ok, waited
            return
        script(work)

    install_handler(handler)
    return how


def test_a_case_waiting_on_a_person_is_not_woken_again(
        swept: dict[str, Any], parking: dict[str, Any], postgres_url: str) -> None:  # noqa: F811
    _file(swept, "8101", supplier="nopo")
    case = "example_invoice:8101"
    assert wait_until(lambda: parking["runs"] == [case] and _open_items(postgres_url, case) != []
                      and _claim(postgres_url, case).get("waiting_on") == "person")
    [item] = _open_items(postgres_url, case)
    assert _claim(postgres_url, case)["waiting_item"] == item["id"]

    for _ in range(3):  # three ticks, no backoff at all
        assert sweep(swept["runtime"], backoff_minutes=0) == 0
    assert parking["runs"] == [case]
    assert len(_open_items(postgres_url, case)) == 1  # not one per tick


def test_the_answer_lets_the_sweep_look_again(
        per_user_client: TestClient, swept: dict[str, Any], parking: dict[str, Any],  # noqa: F811
        postgres_url: str) -> None:
    _file(swept, "8102", supplier="nopo")
    case = "example_invoice:8102"
    assert wait_until(lambda: _claim(postgres_url, case).get("waiting_on") == "person")
    [item] = _open_items(postgres_url, case)
    decided = per_user_client.post(f"/api/inbox/{item['id']}/decision",
                                   json={"decision": "reject", "note": "no PO yet"},
                                   headers=swept["people"]["alice"])
    assert decided.status_code == 200, decided.text
    assert _claim(postgres_url, case)["waiting_on"] is None  # cleared with the answer
    assert sweep(swept["runtime"], backoff_minutes=0) == 1
    assert wait_until(lambda: parking["runs"] == [case, case])


def test_a_missed_clear_never_strands_a_case(
        swept: dict[str, Any], parking: dict[str, Any], postgres_url: str) -> None:  # noqa: F811
    _file(swept, "8103", supplier="nopo")
    case = "example_invoice:8103"
    assert wait_until(lambda: _claim(postgres_url, case).get("waiting_on") == "person")
    [item] = _open_items(postgres_url, case)
    # Closed behind Cradle's back: the claim still says it waits, the item says no.
    _sql(postgres_url, "UPDATE inbox_items SET state = 'cancelled', resolved_at = now() WHERE id = %s", item["id"])
    assert _claim(postgres_url, case).get("waiting_on") == "person"
    assert sweep(swept["runtime"], backoff_minutes=0) == 1


def test_a_case_waiting_on_a_person_raises_no_stuck_item(
        swept: dict[str, Any], parking: dict[str, Any], postgres_url: str) -> None:  # noqa: F811
    _file(swept, "8104", supplier="nopo")
    case = "example_invoice:8104"
    assert wait_until(lambda: _claim(postgres_url, case).get("waiting_on") == "person")
    ap.INVOICES["8104"]["since"] = datetime.now(UTC) - timedelta(hours=72)  # past 48 h
    sweep(swept["runtime"], backoff_minutes=0)
    assert [i["kind"] for i in _open_items(postgres_url, case)] == ["question"]


def test_an_outside_wait_holds_until_its_time(
        swept: dict[str, Any], parking: dict[str, Any], postgres_url: str) -> None:  # noqa: F811
    parking["park"] = "wait"
    _file(swept, "8105", supplier="nopo")
    case = "example_invoice:8105"
    assert wait_until(lambda: _claim(postgres_url, case).get("waiting_on") == "outside")
    waiting = _claim(postgres_url, case)
    assert waiting["waiting_reason"] == "asked the supplier for the purchase order"
    assert _open_items(postgres_url, case) == []  # nobody inside is asked
    assert sweep(swept["runtime"], backoff_minutes=0) == 0

    _sql(postgres_url, "UPDATE work_claims SET waiting_until = now() - interval '1 minute' "
                       "WHERE case_ref = %s", case)
    assert sweep(swept["runtime"], backoff_minutes=0) == 1
    assert wait_until(lambda: parking["runs"] == [case, case])


def test_an_outside_wait_needs_a_case_being_worked_and_a_limit(
        swept: dict[str, Any], postgres_url: str) -> None:  # noqa: F811
    adapter, matching = swept["adapter"], swept["matching"]
    agent = adapter.principal(matching["agent_id"])
    outside_a_run = adapter.call(agent, "wait_for_outside_reply",
                                 {"hours": 2, "reason": "supplier"})
    assert not outside_a_run.ok and "no case to wait on" in (outside_a_run.detail or "")
    not_claimed = adapter.call(agent, "wait_for_outside_reply",
                               {"hours": 2, "reason": "supplier",
                                "case_ref": "example_invoice:9999"})
    assert not not_claimed.ok and "not working on" in (not_claimed.detail or "")

    assert claims.claim(matching["id"], "example_invoice:9998", "t", 5)
    too_long = adapter.call(agent, "wait_for_outside_reply",
                            {"hours": 24 * 31, "reason": "supplier",
                             "case_ref": "example_invoice:9998"})
    assert not too_long.ok and "between 1 and 720 hours" in (too_long.detail or "")


def test_a_new_claim_starts_the_case_over(swept: dict[str, Any], postgres_url: str) -> None:  # noqa: F811
    seat = swept["matching"]["id"]
    assert claims.claim(seat, "example_invoice:9997", "first", 5)
    from agent.transactions import connection, unit_of_work

    with unit_of_work(), connection().cursor() as cur:
        assert claims.wait_outside(cur, seat, "example_invoice:9997", 3, "supplier")
    claims.release(seat, "example_invoice:9997", "first")
    assert _claim(postgres_url, "example_invoice:9997")["waiting_on"] == "outside"  # stands
    _sql(postgres_url, "UPDATE work_claims SET expires_at = now() WHERE case_ref = %s",
         "example_invoice:9997")
    assert claims.claim(seat, "example_invoice:9997", "second", 5)  # a fresh event
    assert _claim(postgres_url, "example_invoice:9997")["waiting_on"] is None
