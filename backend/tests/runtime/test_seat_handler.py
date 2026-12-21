"""The reference seat handler: an agent seat doing its job when an event wakes it."""

from __future__ import annotations

from typing import Any

import pytest

from agent.authz import Principal
from agent.runtime import seat_handler as seat_mod
from agent.runtime import session as session_mod
from agent.runtime.seat_handler import ReferenceSeatHandler
from agent.seats.profile import SeatProfile
from agent.seats.runtime import SeatWork, Wake
from agent.settings import Settings
from agent.tools import CustomTool
from tests.runtime.fakes import FakeAdapter, FakeHippo, ScriptedLlm


def read_invoice(principal: Principal, invoice_id: str) -> dict[str, Any]:
    return {}


_WAKE = Wake(seat_id="seat-1", agent_id="agent-1", event_key="example_invoice.received.succeeded",
             case_ref="example_invoice:4471", entity_id="4471")


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    import hippodb_agent.memory.client as client_mod

    FakeHippo.instances.clear()
    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    box: dict[str, Any] = {"llm": ScriptedLlm(("read_invoice", {"invoice_id": "4471"}),
                                              "Filed invoice 4471."), "models": []}

    def fake_build_llm(_settings: Settings, model: str = "") -> ScriptedLlm:
        box["models"].append(model)
        return box["llm"]

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    monkeypatch.setattr(session_mod, "build_llm", fake_build_llm)
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    monkeypatch.setattr(seat_mod, "seat_profile", lambda _seat: SeatProfile(
        title="Document Intake", job="Files each document to its client.",
        fabric="acme_seat_intake"))
    return box


def _work(adapter: FakeAdapter, renewals: list[int]) -> SeatWork:
    return SeatWork(wake=_WAKE, principal="principal:agent-1", adapter=adapter,  # type: ignore[arg-type]
                    renew=lambda: renewals.append(1) or True)


def test_a_wake_up_runs_the_agent_through_the_gate(wired: dict[str, Any]) -> None:
    adapter = FakeAdapter(tools_offered=[CustomTool("read_invoice", "Read.", read_invoice)])
    renewals: list[int] = []

    ReferenceSeatHandler(Settings(seat_model="anthropic/claude-sonnet-5-5"))(
        _work(adapter, renewals))

    assert adapter.calls == [("principal:agent-1", "read_invoice", {"invoice_id": "4471"})]
    assert renewals == [1]  # the claim is renewed on every tool call
    llm = wired["llm"]
    assert "Files each document to its client." in llm.seen_systems[0]
    assert wired["models"] == ["anthropic/claude-sonnet-5-5"]  # SEAT_MODEL, not MODEL
    hippo = FakeHippo.instances[-1]
    assert hippo.fabric == "acme_seat_intake" and hippo.closed


def test_the_wake_message_carries_ids_only() -> None:
    from agent.runtime.prompts import wake_message

    text = wake_message(_WAKE.event_key, _WAKE.case_ref, _WAKE.entity_id)
    assert "example_invoice:4471" in text and "4471" in text
    assert "Read the record" in text


def test_a_retired_seat_is_not_run(wired: dict[str, Any],
                                   monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(seat_mod, "seat_profile", lambda _seat: None)
    adapter = FakeAdapter()
    ReferenceSeatHandler(Settings())(_work(adapter, []))
    assert adapter.calls == [] and FakeHippo.instances == []


def test_a_session_that_will_not_build_drops_the_run(
    wired: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hangs(*_args: Any) -> Any:
        raise TimeoutError

    monkeypatch.setattr(seat_mod, "open_session", hangs)
    adapter = FakeAdapter()
    ReferenceSeatHandler(Settings())(_work(adapter, []))
    assert adapter.calls == []


def test_the_woken_case_reaches_the_per_turn_sections(
    wired: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The run's open loops are read for the case it was woken for, so that case's
    loops come first (CRADLE-DECISIONS.md #87)."""

    class Sections:
        keys = ("authority", "open_loops", "lessons")

        def __init__(self, principal: Any, tools: Any, case_ref: str | None = None) -> None:
            self.case_ref = case_ref

        def __call__(self) -> dict[str, str]:
            return {"authority": "- read_invoice", "open_loops": f"woken for {self.case_ref}",
                    "lessons": "- When you use read_invoice: be brief"}

    monkeypatch.setattr(seat_mod, "SeatContext", Sections)
    wired["llm"] = ScriptedLlm("Nothing to do.")
    adapter = FakeAdapter(tools_offered=[CustomTool("read_invoice", "Read.", read_invoice)])

    ReferenceSeatHandler(Settings())(_work(adapter, []))

    system = wired["llm"].seen_systems[0]
    assert "## What you are waiting on\nwoken for example_invoice:4471" in system
    assert "## What you may do\n- read_invoice" in system
    assert "## What people corrected\n- When you use read_invoice: be brief" in system
