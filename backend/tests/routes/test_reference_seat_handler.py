"""The reference seat handler on the §8 AP flow — events, gate, limits, inbox.

The same flow as ``test_seat_runtime.py``, with Cradle's reference seat handler
in place of the scripted one: each wake-up builds the seat's real SDK agent, and
only the LLM and HippoDb are faked. So an invoice filed by AP Intake wakes AP
Matching, whose agent calls ``match_invoice`` through the gate, which wakes AP
Payment Preparation — and a call beyond that seat's limit lands in the owner's
inbox instead of running.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hippodb_agent.core.llm import LlmResponse, ToolCall

from agent.runtime import session as session_mod
from agent.runtime.seat_handler import ReferenceSeatHandler
from agent.seats.runtime import install_handler
from agent.settings import Settings
from tests.events.conftest import wait_until
from tests.routes._seat_flow import Script, _file, _history
from tests.routes.test_org_chart_routes import _until
from tests.runtime.fakes import FakeHippo


class SeatLlm:
    """Plays each seat's model from its system prompt: one tool call, then done."""

    model = "fake/model"

    def select_model(self, _message: str) -> str:
        return self.model

    def chat(self, system: str, messages: list, tools: list, model: str | None = None,
             ) -> LlmResponse:
        if isinstance(messages[-1].get("content"), list):  # tool results came back
            return LlmResponse(text="Done.", stop_reason="end_turn")
        found = re.search(r"record `([^`]+)`", messages[-1]["content"])
        invoice = found.group(1) if found else ""
        if 'seat "AP Matching"' in system:
            return _call("match_invoice", invoice_id=invoice, purchase_order="PO-1")
        if 'seat "AP Payment Preparation"' in system:
            return _call("add_invoices_to_run", run_id="R-12", invoice_ids=[invoice])
        return LlmResponse(text="Nothing for me.", stop_reason="end_turn")


def _call(name: str, **args: Any) -> LlmResponse:
    return LlmResponse(tool_calls=[ToolCall(id=f"c-{name}", name=name, input=args)],
                       stop_reason="tool_use")


@pytest.fixture
def reference(flow: dict[str, Any], script: Script,
              monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    import hippodb_agent.memory.client as client_mod

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    monkeypatch.setattr(session_mod, "build_llm", lambda _s, model="": SeatLlm())
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    install_handler(ReferenceSeatHandler(Settings()))  # the script fixture uninstalls it
    return flow


def test_an_invoice_moves_through_the_seats_on_the_reference_handler(
    reference: dict[str, Any], postgres_url: str,
) -> None:
    _file(reference, "4471")
    assert wait_until(lambda: len(_history(postgres_url, "4471")) == 3, timeout=30)
    assert _history(postgres_url, "4471") == [
        "example_invoice:ingest", "example_invoice:match", "example_payment_run:add_invoice"]


def test_a_call_beyond_the_seats_limit_goes_to_the_owners_inbox(
    per_user_client: TestClient, reference: dict[str, Any], postgres_url: str,
) -> None:
    c, alice, payments = per_user_client, reference["people"]["alice"], reference["payments"]
    limited = c.put(
        f"/api/org/agents/{payments['id']}/delegations/example_payment_run:add_invoice/condition",
        json={"condition": "args.run_id == 'R-99'", "description": "Only run R-99"},
        headers=alice)
    assert limited.status_code in (200, 204), limited.text
    _until(lambda: bool(c.get(f"/api/org/agents/{payments['id']}", headers=alice)
                        .json()["limits"]))

    _file(reference, "5100")

    def beyond_limits_item() -> bool:
        items = c.get("/api/inbox", headers=alice).json()["items"]
        return any(i["kind"] == "beyond_limits" for i in items)

    assert wait_until(beyond_limits_item, timeout=30)
    assert _history(postgres_url, "5100") == ["example_invoice:ingest", "example_invoice:match"]
