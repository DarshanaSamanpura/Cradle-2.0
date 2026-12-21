"""An agent seat told its authority from the database, on every turn — end to end
(CRADLE-DECISIONS.md #86). The chart is the inbox fixture's: AP Payment
Preparation under Alice, delegated preparing, releasing and annotating payment runs."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.runtime import session as session_mod
from agent.runtime.seat_context import SeatContext
from agent.runtime.session import SessionSpec, Turn, open_session, run_turn
from agent.seats.authority import describe_authority
from agent.settings import Settings
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_agent_limits import _condition, _prepare
from tests.routes.test_budgets_and_facts import _budget
from tests.routes.test_org_chart_routes import _until
from tests.runtime.fakes import FakeHippo, ScriptedLlm


def _statement(org: dict[str, Any]) -> str:
    adapter: AgentAdapter = org["adapter"]
    principal = adapter.principal(org["payments"]["agent_id"])
    return describe_authority(principal, adapter.tools(principal))


def test_the_statement_is_read_from_the_seats_delegations_limits_and_budget(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    assert _condition(c, alice, seat["id"], "args.total <= 25000",
                      "Payment runs up to 25,000; a larger one goes to Alice.").status_code == 200
    assert _budget(c, alice, seat["id"], 50, metric="calls").status_code == 200
    _until(lambda: "goes to Alice" in _statement(inbox_org) and "calls:" in _statement(inbox_org))
    assert _prepare(inbox_org["adapter"], seat["agent_id"], 100).ok

    text = _statement(inbox_org)
    assert "- prepare_payment_run: Prepare a payment run" in text
    assert "  Limit: Payment runs up to 25,000; a larger one goes to Alice." in text
    assert "- release_payment_run" in text and "(it cannot be undone)" in text
    assert "- calls: 1 of 50 used today, 49 left." in text
    assert "Always yours: ask_owner, reply_to_owner, read_my_item" in text


def test_a_kept_session_is_told_a_changed_limit_on_its_next_turn(
    per_user_client: TestClient, inbox_org: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hippodb_agent.memory.client as client_mod

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    llm = ScriptedLlm("one", "two")
    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    monkeypatch.setattr(session_mod, "build_llm", lambda _s, _m="": llm)
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    adapter: AgentAdapter = inbox_org["adapter"]
    _condition(c, alice, seat["id"], "args.total <= 25000", "Up to 25,000 a run")
    _until(lambda: "Up to 25,000 a run" in _statement(inbox_org))

    async def two_turns() -> None:
        settings = Settings()
        context = SeatContext(lambda: adapter.principal(seat["agent_id"]), adapter.tools)
        session = await open_session(settings, SessionSpec(
            "acme_seat_payments", "## What you may do\n{authority}\n", context=context))
        _ = [x async for x in run_turn(session, settings, Turn("hi", "c1"))]
        _condition(c, alice, seat["id"], "args.total <= 5000", "Up to 5,000 a run")
        _until(lambda: "Up to 5,000 a run" in _statement(inbox_org))
        _ = [x async for x in run_turn(session, settings, Turn("again", "c1"))]

    asyncio.run(two_turns())

    first, second = llm.seen_systems
    assert "Limit: Up to 25,000 a run" in first
    assert "Limit: Up to 5,000 a run" in second and "25,000" not in second
