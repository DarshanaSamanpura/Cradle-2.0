"""The work as a workflow — the process map, the case view and bottlenecks, as
data (EVENT-DRIVEN-WORK.md §9, CRADLE-DECISIONS.md #33)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import records
from tests.events.conftest import wait_until
from tests.fixtures.services import ap
from tests.routes._seat_flow import _file, _history, _subscribe
from tests.routes.conftest import PROCESS_CAPABILITIES
from tests.routes.test_org_chart_routes import _seat_group, _until

Headers = dict[str, str]


@pytest.fixture
def viewed(per_user_client: TestClient, flow: dict[str, Any]) -> dict[str, Any]:
    """The flow, with every seat allowed the process views."""
    for seat in flow["seats"].values():
        _seat_group(per_user_client, flow["admin"], seat, *PROCESS_CAPABILITIES)
    alice = flow["people"]["alice"]
    _until(lambda: per_user_client.get("/api/process/map", headers=alice).status_code == 200)
    return flow


def _get(c: TestClient, auth: Headers, path: str) -> Any:
    return c.get(path, headers=auth)


def _titles(c: TestClient, flow: dict[str, Any]) -> dict[str, str]:
    chart = c.get("/api/org/chart", headers=flow["admin"]).json()
    return {p["id"]: p["title"] for p in chart}


# ── The process map ─────────────────────────────────────────────────


def test_the_map_is_generated_from_what_runs(
    per_user_client: TestClient, viewed: dict[str, Any],
) -> None:
    c = per_user_client
    titles = {**_titles(c, viewed), "outside": "outside"}
    graph = _get(c, viewed["people"]["alice"], "/api/process/map").json()
    assert {n["title"] for n in graph["nodes"]} >= {
        "AP Accountant", "AP Intake", "AP Matching", "AP Payment Preparation", "AP Chasing"}

    def edges(kind: str) -> set[tuple[str, str, str]]:
        return {(titles[e["from"]], titles[e["to"]], e.get("event") or e.get("capability") or "")
                for e in graph["edges"] if e["kind"] == kind}

    assert ("AP Intake", "AP Matching", "example_invoice.ingest.succeeded") in edges("event")
    assert ("AP Matching", "AP Payment Preparation", "example_invoice.match.succeeded") in edges("event")
    assert ("AP Payment Preparation", "AP Accountant", "") in edges("escalation")
    assert ("AP Payment Preparation", "AP Accountant", "example_payment_run:release") in edges("confirm")


def test_each_person_sees_the_map_of_their_own_part_of_the_chart(
    per_user_client: TestClient, viewed: dict[str, Any],
) -> None:
    c = per_user_client
    fiona = {n["title"] for n in _get(c, viewed["people"]["fiona"], "/api/process/map")
             .json()["nodes"]}
    bob = {n["title"] for n in _get(c, viewed["people"]["bob"], "/api/process/map")
           .json()["nodes"]}
    assert {"Finance Manager", "AP Accountant", "AP Matching", "Payroll"} <= fiona
    assert bob == {"Payroll"}


def test_a_filter_is_shown_as_a_labelled_branch(
    per_user_client: TestClient, viewed: dict[str, Any],
) -> None:
    c, alice = per_user_client, viewed["people"]["alice"]
    seat = viewed["matching"]["id"]
    c.delete(f"/api/org/agents/{seat}/subscriptions/example_invoice.ingest.succeeded", headers=alice)
    _subscribe(c, alice, seat, "example_invoice.ingest.succeeded", filter="body.total <= 10000",
               filter_description="Up to 10,000")
    graph = _get(c, alice, "/api/process/map").json()
    labels = {e["label"] for e in graph["edges"]
              if e["kind"] == "event" and e["event"] == "example_invoice.ingest.succeeded"}
    assert labels == {"Up to 10,000"}


# ── The case view ───────────────────────────────────────────────────


def test_a_case_tells_its_whole_story(
    per_user_client: TestClient, viewed: dict[str, Any], postgres_url: str,
) -> None:
    c, alice = per_user_client, viewed["people"]["alice"]
    _file(viewed, "4471")
    assert wait_until(lambda: len(_history(postgres_url, "4471")) == 3, timeout=15)
    adapter = viewed["adapter"]
    asked = adapter.call(adapter.principal(viewed["payments"]["agent_id"]), "annotate_invoice",
                         {"invoice_id": "4471", "note": "price rise"})
    assert asked.error == "sent_to_owner"

    case = _get(c, alice, "/api/process/cases/example_invoice:4471").json()
    assert [(h["case"], h["capability"], h["seat"]) for h in case["history"]] == [
        ("example_invoice:4471", "example_invoice:ingest", "AP Intake"),
        ("example_invoice:4471", "example_invoice:match", "AP Matching"),
        ("example_payment_run:(not visible to you)", "example_payment_run:add_invoice",
         "AP Payment Preparation")]
    assert case["history"][-1]["related"] == ["example_invoice:4471"]
    assert case["where"] == {"last_step": "example_payment_run:add_invoice",
                             "waiting_on": ["AP Accountant"]}
    [item] = case["items"]
    assert (item["kind"], item["state"], item["overdue"]) == ("confirmation", "open", False)
    _until(lambda: any(r["capability"] == "example_invoice:annotate" for r in _get(
        c, alice, "/api/process/cases/example_invoice:4471").json()["refusals"]))


@pytest.fixture
def kandy_only(per_user_client: TestClient, viewed: dict[str, Any]) -> Headers:
    """Bob's seat may read invoices — Kandy's only. A principal-scope restriction,
    because principal scope always narrows; a group's would be OR-ed away by the
    seat's other, unrestricted grant of the same resource."""
    c, admin = per_user_client, viewed["admin"]
    response = c.post("/api/admin/restrictions", headers=admin, json={
        "scope": "principal", "target_id": viewed["seats"]["payroll"], "resource": "example_invoice",
        "row_predicate": {"field": "home", "op": "eq", "value": "kandy"}})
    assert response.status_code == 201, response.text
    bob = viewed["people"]["bob"]
    _until(lambda: "example_invoice" in c.get("/api/me/entitlements", headers=bob).json()["row_filters"])
    return bob


def test_a_row_filtered_person_sees_only_cases_their_filter_admits(
    per_user_client: TestClient, viewed: dict[str, Any], kandy_only: Headers,
    postgres_url: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    c = per_user_client
    for invoice, home in (("5001", "kandy"), ("5002", "colombo")):
        _file(viewed, invoice)
        ap.INVOICES[invoice]["home"] = home
    assert wait_until(lambda: len(_history(postgres_url, "5001")) == 3, timeout=15)

    seen = _get(c, kandy_only, "/api/process/cases/example_invoice:5001")
    assert seen.status_code == 200
    assert seen.json()["history"][-1]["case"] == "example_payment_run:(not visible to you)"
    assert _get(c, kandy_only, "/api/process/cases/example_invoice:5002").status_code == 404

    monkeypatch.delitem(records._LOADERS, "example_invoice")  # no loader: refused, never shown
    assert _get(c, kandy_only, "/api/process/cases/example_invoice:5001").status_code == 404


@pytest.mark.parametrize("case_ref", ["example_payment_run:R-12", "nonsense", "invoice:"])
def test_a_case_you_cannot_read_is_not_found(
    per_user_client: TestClient, viewed: dict[str, Any], case_ref: str,
) -> None:
    assert _get(per_user_client, viewed["people"]["bob"],
                f"/api/process/cases/{case_ref}").status_code == 404


# ── Bottlenecks ─────────────────────────────────────────────────────


def test_bottlenecks_count_waiting_and_stuck_work(
    per_user_client: TestClient, viewed: dict[str, Any],
) -> None:
    c, alice = per_user_client, viewed["people"]["alice"]
    seat = viewed["matching"]["id"]
    c.delete(f"/api/org/agents/{seat}/subscriptions/example_invoice.ingest.succeeded", headers=alice)
    _subscribe(c, alice, seat, "example_invoice.ingest.succeeded", pile="example_invoice:unmatched",
               stuck_after_hours=48)
    for invoice in ("6001", "6002"):
        _file(viewed, invoice, supplier="nopo")  # parked: stays unmatched
    ap.INVOICES["6001"]["since"] = datetime.now(UTC) - timedelta(days=3)
    adapter = viewed["adapter"]
    adapter.call(adapter.principal(viewed["payments"]["agent_id"]), "release_payment_run",
                 {"run_id": "R-1"})

    view = _get(c, alice, "/api/process/bottlenecks").json()
    [pile] = view["piles"]
    assert (pile["seat"], pile["pile"], pile["waiting"], pile["stuck"], pile["more"]) == (
        "AP Matching", "example_invoice:unmatched", 2, 1, False)
    assert {(i["title"], i["kind"]) for i in view["items"]} == {("AP Accountant", "confirmation")}


def test_the_views_need_their_capabilities(
    per_user_client: TestClient, flow: dict[str, Any],
) -> None:
    bob = flow["people"]["bob"]
    for path in ("/api/process/map", "/api/process/cases/example_invoice:1", "/api/process/bottlenecks"):
        assert per_user_client.get(path, headers=bob).status_code == 403
