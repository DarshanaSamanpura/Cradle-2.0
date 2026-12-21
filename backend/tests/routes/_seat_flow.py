"""The AP flow the seat-runtime and process tests share: scripted agents for
AP Matching, Senior Matching and AP Payment Preparation, and helpers to file
invoices and read a case's journal. The fixtures using them are in conftest."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from agent.seats.runtime import SeatWork
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_authz_routes import _sql

Headers = dict[str, str]


class Script:
    """Each seat's agent, as a few lines: what it does when woken."""

    def __init__(self) -> None:
        self.runs: list[tuple[str, str]] = []

    def __call__(self, work: SeatWork) -> None:
        title = self.titles[work.wake.seat_id]
        self.runs.append((title, work.wake.case_ref))
        invoice = work.wake.entity_id
        record = work.call("read_invoice", invoice_id=invoice).result  # never trust the event
        if title in ("AP Matching", "Senior Matching"):
            if record.get("status") != "filed" or record.get("supplier") == "nopo":
                return  # already done — or parked, waiting for a purchase order
            assert work.call("match_invoice", invoice_id=invoice, purchase_order="PO-1").ok
        elif title == "AP Payment Preparation":
            if record.get("status") != "matched":
                return
            assert work.call("add_invoices_to_run", run_id="R-12", invoice_ids=[invoice]).ok

    titles: dict[str, str] = {}


def _subscribe(c: TestClient, auth: Headers, seat: str, event: str, **filter_: Any) -> Any:
    return c.post(f"/api/org/agents/{seat}/subscriptions",
                  json={"event_key": event, **filter_}, headers=auth)


def _file(flow: dict[str, Any], invoice: str, total: float = 1200,
          supplier: str = "acme") -> None:
    adapter: AgentAdapter = flow["adapter"]
    filed = adapter.call(adapter.principal(flow["intake"]["agent_id"]), "ingest_invoice",
                         {"invoice_id": invoice, "supplier": supplier, "total": total})
    assert filed.ok, filed


def _history(url: str, invoice: str) -> list[str]:
    return [r["capability"] for r in _sql(
        url, "SELECT capability FROM case_journal WHERE case_ref = %s OR %s = ANY(related) "
             "ORDER BY at", f"example_invoice:{invoice}", f"example_invoice:{invoice}")]
