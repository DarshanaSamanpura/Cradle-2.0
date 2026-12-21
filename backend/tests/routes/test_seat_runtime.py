"""The seat runtime — the §8 invoice moving through the AP seats on events alone
(EVENT-DRIVEN-WORK.md §1–§6, CRADLE-DECISIONS.md #32).

A scripted handler stands in for each seat's agent. Nobody asks any seat for
anything: AP Intake files the invoice, and everything after it is woken by the
event of the step before.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.seats import claims
from agent.seats.runtime import SeatRuntime, Wake, install_handler
from agent.seats.sweep import sweep
from tests.events.conftest import wait_until
from tests.fixtures.services import ap
from tests.routes._seat_flow import Script, _file, _history, _subscribe
from tests.routes.test_agent_seat_routes import _agent, _delegate
from tests.routes.test_authz_routes import _sql
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]


# ── The flow ────────────────────────────────────────────────────────


def test_an_invoice_moves_through_the_seats_on_events_alone(
    flow: dict[str, Any], script: Script, postgres_url: str,
) -> None:
    _file(flow, "4471")
    assert wait_until(lambda: len(_history(postgres_url, "4471")) == 3, timeout=15)
    assert _history(postgres_url, "4471") == [
        "example_invoice:ingest", "example_invoice:match", "example_payment_run:add_invoice"]
    assert script.runs == [("AP Matching", "example_invoice:4471"),
                           ("AP Payment Preparation", "example_invoice:4471")]
    correlations = {r["correlation_id"] for r in _sql(
        postgres_url, "SELECT correlation_id FROM case_journal WHERE case_ref = 'example_invoice:4471' "
                      "OR 'example_invoice:4471' = ANY(related)")}
    assert len(correlations) == 1  # one trace from filing to the payment run


def test_a_filter_routes_large_invoices_to_senior_matching(
    per_user_client: TestClient, flow: dict[str, Any], script: Script, postgres_url: str,
) -> None:
    c, alice = per_user_client, flow["people"]["alice"]
    senior = _agent(c, alice, "Senior Matching")
    _delegate(c, alice, senior["id"], "example_invoice:read", "example_invoice:match")
    script.titles[senior["id"]] = "Senior Matching"
    c.delete(f"/api/org/agents/{flow['matching']['id']}/subscriptions/example_invoice.ingest.succeeded",
             headers=alice)
    big = {"filter": "body.total > 10000", "filter_description": "Over 10,000"}
    small = {"filter": "body.total <= 10000", "filter_description": "Up to 10,000"}
    assert _subscribe(c, alice, senior["id"], "example_invoice.ingest.succeeded", **big).status_code == 201
    assert _subscribe(c, alice, flow["matching"]["id"], "example_invoice.ingest.succeeded",
                      **small).status_code == 201
    _until(lambda: "example_invoice:read" in flow["adapter"].principal(senior["agent_id"])
           .permissions.capabilities)
    flow["runtime"].routes.reload()

    _file(flow, "9001", total=12400)
    _file(flow, "9002", total=900)
    assert wait_until(lambda: len(_history(postgres_url, "9001")) == 3
                      and len(_history(postgres_url, "9002")) == 3, timeout=15)
    matched_by = {case: title for title, case in script.runs if "Matching" in title}
    assert matched_by == {"example_invoice:9001": "Senior Matching", "example_invoice:9002": "AP Matching"}


def test_a_seat_is_never_woken_by_its_own_actions(
    per_user_client: TestClient, flow: dict[str, Any], script: Script, postgres_url: str,
) -> None:
    c, alice, payments = per_user_client, flow["people"]["alice"], flow["payments"]
    assert _subscribe(c, alice, payments["id"], "example_payment_run.add_invoice.succeeded"
                      ).status_code == 201
    flow["runtime"].routes.reload()
    _file(flow, "4471")
    assert wait_until(lambda: len(_history(postgres_url, "4471")) == 3, timeout=15)
    assert [t for t, _ in script.runs].count("AP Payment Preparation") == 1


def test_a_seat_that_cannot_read_the_record_is_not_woken(
    per_user_client: TestClient, flow: dict[str, Any], script: Script, postgres_url: str,
) -> None:
    c, alice, matching = per_user_client, flow["people"]["alice"], flow["matching"]
    c.delete(f"/api/org/agents/{matching['id']}/delegations/example_invoice:read", headers=alice)
    _until(lambda: "example_invoice:read" not in flow["adapter"].principal(matching["agent_id"])
           .permissions.capabilities)
    _file(flow, "4471")
    assert not wait_until(lambda: bool(script.runs), timeout=2)


# ── Declaring subscriptions ─────────────────────────────────────────


@pytest.mark.parametrize(("event", "extra", "status"), [
    ("example_invoice.nothing.succeeded", {}, 404),
    ("payroll.run.succeeded", {}, 404),
    ("example_invoice.ingest.failed", {}, 403),                    # read hears successes only
    ("example_invoice.ingest.succeeded", {"filter": "body.total >"}, 422),
    ("example_invoice.ingest.succeeded", {"filter": "true"}, 422),  # no sentence
])
def test_an_unusable_subscription_is_refused(
    per_user_client: TestClient, flow: dict[str, Any], event: str, extra: dict[str, str],
    status: int,
) -> None:
    seat = flow["payments"]["id"]
    response = _subscribe(per_user_client, flow["people"]["alice"], seat, event, **extra)
    assert response.status_code == status, response.text


def test_only_its_manager_subscribes_a_seat_and_the_seat_page_shows_it(
    per_user_client: TestClient, flow: dict[str, Any],
) -> None:
    c, seat = per_user_client, flow["matching"]["id"]
    assert _subscribe(c, flow["people"]["bob"], seat, "example_invoice.match.succeeded").status_code == 403
    assert _subscribe(c, flow["people"]["alice"], seat, "example_invoice.ingest.succeeded"
                      ).status_code == 409  # already
    detail = c.get(f"/api/org/agents/{seat}", headers=flow["people"]["alice"]).json()
    assert [s["event_key"] for s in detail["subscriptions"]] == ["example_invoice.ingest.succeeded"]


def test_the_seat_page_offers_exactly_what_subscribe_accepts(
    per_user_client: TestClient, flow: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, flow["people"]["alice"], flow["payments"]["id"]
    detail = c.get(f"/api/org/agents/{seat}", headers=alice).json()
    offered = detail["subscribable"]
    assert offered and not {s["event_key"] for s in detail["subscriptions"]} & set(offered)
    assert "example_invoice.ingest.failed" not in offered  # read hears successes only
    assert "example_invoice:unmatched" in {p["name"] for p in detail["piles"]}
    for event in offered:
        assert _subscribe(c, alice, seat, event).status_code == 201, event
    after = c.get(f"/api/org/agents/{seat}", headers=alice).json()
    assert after["subscribable"] == []


# ── Claims and the queue ────────────────────────────────────────────


def test_one_claim_per_seat_and_case_and_an_expired_lease_is_taken_over(
    flow: dict[str, Any], postgres_url: str,
) -> None:
    seat = flow["matching"]["id"]
    assert claims.claim(seat, "example_invoice:1", "a", 15)
    assert not claims.claim(seat, "example_invoice:1", "b", 15)
    assert claims.claim(flow["payments"]["id"], "example_invoice:1", "c", 15)  # another seat: its own
    _sql(postgres_url, "UPDATE work_claims SET expires_at = now() - interval '1 minute' "
                       "WHERE claimed_by = 'a'")
    assert claims.claim(seat, "example_invoice:1", "b", 15)
    assert not claims.renew(seat, "example_invoice:1", "a", 15)  # a lost it
    claims.release(seat, "example_invoice:1", "a")                # a releasing does nothing
    assert not claims.claim(seat, "example_invoice:1", "d", 15)


def test_a_duplicate_wake_up_runs_once(flow: dict[str, Any], script: Script) -> None:
    runtime: SeatRuntime = flow["runtime"]
    matching = flow["matching"]
    wake = Wake(matching["id"], matching["agent_id"], "example_invoice.ingest.succeeded",
                "example_invoice:5", "5", str(uuid.uuid4()))
    claims.claim(matching["id"], "example_invoice:5", "held-elsewhere", 15)
    assert runtime.process(wake) is False  # another worker holds it
    assert script.runs == []


def test_a_full_queue_drops_the_wake_up(flow: dict[str, Any]) -> None:
    runtime = SeatRuntime(flow["adapter"], flow["runtime"]._gate, workers=0, queue_size=1)
    wake = Wake("s", "a", "k", "example_invoice:1", "1")
    assert runtime.enqueue(wake) is True
    assert runtime.enqueue(wake) is False


def test_without_a_handler_nothing_runs(flow: dict[str, Any]) -> None:
    install_handler(None)
    matching = flow["matching"]
    assert flow["runtime"].process(Wake(matching["id"], matching["agent_id"], "k",
                                        "example_invoice:6", "6")) is False


# ── Sweeps and stuck states (EVENT-DRIVEN-WORK.md §7, §8) ───────────


@pytest.fixture
def swept(per_user_client: TestClient, flow: dict[str, Any]) -> dict[str, Any]:
    """The same flow, each subscription with its pile."""
    c, alice = per_user_client, flow["people"]["alice"]
    for seat, event, pile_ in ((flow["matching"]["id"], "example_invoice.ingest.succeeded",
                                "example_invoice:unmatched"),
                               (flow["payments"]["id"], "example_invoice.match.succeeded",
                                "example_invoice:matched")):
        c.delete(f"/api/org/agents/{seat}/subscriptions/{event}", headers=alice)
        assert _subscribe(c, alice, seat, event, pile=pile_,
                          stuck_after_hours=48).status_code == 201
    flow["runtime"].routes.reload()
    return flow


def _settle(flow: dict[str, Any], invoices: list[str], url: str, sweeps: int = 6) -> bool:
    """Sweep until every invoice has its three journal entries."""
    for _ in range(sweeps):
        if all(len(_history(url, i)) == 3 for i in invoices):
            return True
        sweep(flow["runtime"], backoff_minutes=0)
        wait_until(lambda: all(len(_history(url, i)) == 3 for i in invoices), timeout=3)
    return all(len(_history(url, i)) == 3 for i in invoices)


def test_lost_events_become_a_delay_not_a_lost_invoice(
    swept: dict[str, Any], postgres_url: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime: SeatRuntime = swept["runtime"]
    deliver, seen = runtime.on_event, {"n": 0}

    def every_other(event: Any) -> None:
        seen["n"] += 1
        if seen["n"] % 2:
            deliver(event)

    monkeypatch.setattr(runtime, "on_event", every_other)
    invoices = ["7001", "7002", "7003"]
    for invoice in invoices:
        _file(swept, invoice)
    assert _settle(swept, invoices, postgres_url)


def test_duplicate_events_do_no_work_twice(
    swept: dict[str, Any], postgres_url: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime: SeatRuntime = swept["runtime"]
    deliver = runtime.on_event

    def twice(event: Any) -> None:
        deliver(event)
        deliver(event)

    monkeypatch.setattr(runtime, "on_event", twice)
    for invoice in ("7101", "7102"):
        _file(swept, invoice)
    assert _settle(swept, ["7101", "7102"], postgres_url)
    for invoice in ("7101", "7102"):
        assert _history(postgres_url, invoice) == [
            "example_invoice:ingest", "example_invoice:match", "example_payment_run:add_invoice"]


def test_a_parked_case_is_left_alone_until_the_backoff_passes(
    swept: dict[str, Any], script: Script, postgres_url: str,
) -> None:
    _file(swept, "7201", supplier="nopo")
    assert wait_until(lambda: ("AP Matching", "example_invoice:7201") in script.runs)
    # The run is recorded inside the handler; its claim is released just after.
    # A sweep before that skips the case as still being worked on, not as parked.
    assert wait_until(lambda: _sql(
        postgres_url, "SELECT 1 FROM work_claims WHERE case_ref = 'example_invoice:7201' "
        "AND finished_at IS NOT NULL") != [])
    runs = len(script.runs)
    assert sweep(swept["runtime"], backoff_minutes=60) == 0  # just looked at it
    assert sweep(swept["runtime"], backoff_minutes=0) == 1
    assert wait_until(lambda: len(script.runs) == runs + 1)


def test_a_case_waiting_too_long_raises_one_stuck_item(
    per_user_client: TestClient, swept: dict[str, Any],
) -> None:
    from datetime import UTC, datetime, timedelta

    _file(swept, "7301", supplier="nopo")
    ap.INVOICES["7301"]["since"] = datetime.now(UTC) - timedelta(days=3)
    sweep(swept["runtime"], backoff_minutes=60)
    sweep(swept["runtime"], backoff_minutes=60)
    stuck = [i for i in per_user_client.get("/api/inbox", headers=swept["people"]["alice"])
             .json()["items"] if i["kind"] == "stuck"]
    assert [(i["title"], i["case_ref"]) for i in stuck] == [
        ("example_invoice:7301 has waited over 48 hours for AP Matching", "example_invoice:7301")]


def test_a_piles_date_counts_in_the_organizations_zone_and_says_so(
    per_user_client: TestClient, swept: dict[str, Any],
) -> None:
    """A pile may say "since" with a date: the start of that day in the
    organization's zone. The stuck item names that zone (CRADLE-DECISIONS.md #74)."""
    from datetime import timedelta

    from agent import business_time

    business_time.configure("Asia/Colombo")  # conftest puts UTC back
    _file(swept, "7302", supplier="nopo")
    since = business_time.today() - timedelta(days=3)
    ap.INVOICES["7302"]["since"] = since
    sweep(swept["runtime"], backoff_minutes=60)
    alice = swept["people"]["alice"]
    stuck = [i for i in per_user_client.get("/api/inbox", headers=alice).json()["items"]
             if i["kind"] == "stuck" and i["case_ref"] == "example_invoice:7302"]
    assert len(stuck) == 1
    body = per_user_client.get(f"/api/inbox/{stuck[0]['id']}", headers=alice).json()[
        "messages"][0]["body"]
    assert body.endswith(f"since {since.isoformat()} 00:00 (Asia/Colombo).")


@pytest.mark.parametrize("body", [{"pile": "example_invoice:nowhere"},
                                  {"stuck_after_hours": 48},
                                  {"pile": "example_invoice:unmatched", "stuck_after_hours": 0}])
def test_a_pile_must_be_declared_and_a_deadline_needs_one(
    per_user_client: TestClient, flow: dict[str, Any], body: dict[str, Any],
) -> None:
    response = _subscribe(per_user_client, flow["people"]["alice"], flow["payments"]["id"],
                          "example_invoice.ingest.succeeded", **body)
    assert response.status_code == 422, response.text
