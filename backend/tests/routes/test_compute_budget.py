"""The compute budget — an agent seat's model tokens, and what happens at the cap
(CRADLE-DECISIONS.md #90). AP Payment Preparation works under Alice; each of its
wakes makes one model round of 600 tokens through the counting client."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from hippodb_agent.core.llm import LlmResponse

from agent.authz import compute
from agent.authz.capabilities import requires
from agent.chat import ChatTarget
from agent.runtime import session as session_mod
from agent.runtime.chat_handler import SdkChatHandler
from agent.runtime.metering import MeteredLlm
from agent.seats.authority import describe_authority
from agent.seats.runtime import SeatRuntime, SeatWork, Wake, install_handler
from agent.settings import Settings
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_budgets_and_facts import _budget, _items
from tests.routes.test_org_chart_routes import _until
from tests.routes.test_seat_runs import _runs
from tests.runtime.fakes import FakeHippo, ScriptedLlm


class _Spends:
    def chat(self, *_args: Any, **_kwargs: Any) -> LlmResponse:
        return LlmResponse(text="ok", stop_reason="end_turn", input_tokens=500, output_tokens=100)


def _round(_work: SeatWork) -> None:
    MeteredLlm(_Spends()).chat("system", [], [])


class _TokenLlm(ScriptedLlm):
    def _next(self, system: str, tools: list[dict]) -> LlmResponse:
        response = super()._next(system, tools)
        response.input_tokens, response.output_tokens = 500, 100
        return response


@pytest.fixture
def runtime(inbox_org: dict[str, Any]) -> Iterator[SeatRuntime]:
    install_handler(_round)
    yield SeatRuntime(inbox_org["adapter"], cast(Any, None), workers=0)
    install_handler(None)
    compute.configure(compute.STOP)


def _wake(org: dict[str, Any], n: int) -> Wake:
    seat = org["payments"]
    return Wake(seat["id"], seat["agent_id"], "example_invoice.ingested",
                f"example_invoice:{n}", str(n))


def _capped(c: TestClient, org: dict[str, Any], cap: float) -> None:
    alice, seat = org["people"]["alice"], org["payments"]
    assert _budget(c, alice, seat["id"], cap, metric="tokens").status_code == 200
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: bool(adapter.principal(seat["agent_id"]).permissions.budgets))


def _at_cap(c: TestClient, org: dict[str, Any], value: str | None) -> Any:
    seat = org["payments"]
    response = c.put(f"/api/org/agents/{seat['id']}/compute-at-cap", json={"at_cap": value},
                     headers=org["people"]["alice"])
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: adapter.principal(seat["agent_id"]).permissions.compute_at_cap == value)
    return response


def test_at_the_cap_a_seat_is_refused_new_runs_and_its_owner_told_once(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    _capped(c, inbox_org, 1000)
    for n in range(4):
        runtime.process(_wake(inbox_org, n))

    newest_first = _runs(c, alice, seat["id"])
    assert [(r["outcome"], r["refused_why"], r["tokens_in"]) for r in newest_first] == [
        ("refused", "tokens", 0), ("refused", "tokens", 0), ("done", None, 500),
        ("done", None, 500)]
    budget_items = [i for i in _items(c, alice) if i["kind"] == "budget"]
    assert [i["title"] for i in budget_items] == [
        "the daily budget for tokens is spent (1200 of 1000) — no new work until it is raised"]
    spend = c.get("/api/org/spend?period=day", headers=alice).json()
    assert spend["totals"]["tokens"] == 1200


def test_measured_seats_run_on_and_either_choice_overrides_the_application(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    _capped(c, inbox_org, 500)
    assert _at_cap(c, inbox_org, "measure").json()["effective"] == "measure"
    for n in range(3):
        runtime.process(_wake(inbox_org, n))
    assert {r["outcome"] for r in _runs(c, alice, seat["id"])} == {"done"}
    assert _prepare_ok(inbox_org)  # the gate lets its calls through as well

    compute.configure(compute.MEASURE)  # the application measures; this seat stops
    assert _at_cap(c, inbox_org, "stop").json()["effective"] == "stop"
    runtime.process(_wake(inbox_org, 9))
    assert _runs(c, alice, seat["id"])[0]["outcome"] == "refused"
    assert not _prepare_ok(inbox_org)

    detail = c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()
    assert (detail["compute_at_cap"], detail["compute_at_cap_effective"]) == ("stop", "stop")
    _at_cap(c, inbox_org, None)
    detail = c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()
    assert (detail["compute_at_cap"], detail["compute_at_cap_effective"]) == (None, "measure")


def _prepare_ok(org: dict[str, Any]) -> bool:
    adapter: AgentAdapter = org["adapter"]
    result = adapter.call(adapter.principal(org["payments"]["agent_id"]), "prepare_payment_run",
                          {"total": 10})
    return bool(result.ok)


def test_a_chat_stops_at_its_next_round_and_the_next_turn_makes_no_model_call(
    per_user_client: TestClient, inbox_org: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hippodb_agent.memory.client as client_mod

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    llm = _TokenLlm(("prepare_payment_run", {"total": 100}), "Prepared.")
    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    monkeypatch.setattr(session_mod, "build_llm", lambda _s, _m="": llm)
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    _capped(c, inbox_org, 500)
    target = ChatTarget(seat["id"], seat["agent_id"], "AP Payment Preparation", "Prepare runs.",
                        "acme_seat_payments", inbox_org["adapter"])

    async def talk() -> list[str]:
        handler = SdkChatHandler(Settings())
        return ["".join([x async for x in handler.respond(text, "alice", target)
                         if isinstance(x, str)])
                for text in ("prepare one", "and another")]

    first, second = asyncio.run(talk())

    assert first.endswith(compute.STOPPED) and second == compute.STOPPED
    assert len(llm.seen_systems) == 1  # the second round and the second turn never ran
    turn_two, turn_one = _runs(c, alice, seat["id"])
    # Its one tool call came after the cap too: the gate refused it, so nothing was written.
    assert (turn_one["outcome"], turn_one["llm_rounds"], turn_one["tool_calls"],
            turn_one["writes"]) == ("refused", 1, 1, 0)
    assert (turn_two["outcome"], turn_two["llm_rounds"]) == ("refused", 0)


def test_the_seat_is_told_what_happens_at_its_cap(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
) -> None:
    c, seat = per_user_client, inbox_org["payments"]
    adapter: AgentAdapter = inbox_org["adapter"]
    _capped(c, inbox_org, 5000)

    def told() -> str:
        principal = adapter.principal(seat["agent_id"])
        return describe_authority(principal, adapter.tools(principal))

    assert "- tokens: 0 of 5000 used today, 5000 left. At the cap you start no new work." in told()
    _at_cap(c, inbox_org, "measure")
    assert "It is measured, not enforced: at the cap you carry on." in told()


def test_only_a_manager_chooses_and_only_stop_or_measure(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, people, seat = per_user_client, inbox_org["people"], inbox_org["payments"]
    url = f"/api/org/agents/{seat['id']}/compute-at-cap"
    assert c.put(url, json={"at_cap": "measure"}, headers=people["bob"]).status_code == 403
    assert c.put(url, json={"at_cap": "pause"}, headers=people["alice"]).status_code == 422


def test_no_capability_may_declare_tokens() -> None:
    with pytest.raises(ValueError, match="'tokens' is counted by Cradle"):
        @requires("example_model:spend", risk="write", ledger={"tokens": "amount"})
        def _spend(principal: Any, amount: float) -> None:
            return None


def test_the_application_choice_is_stop_or_measure() -> None:
    with pytest.raises(ValueError, match="COMPUTE_AT_CAP"):
        compute.configure("pause")
    assert compute.default() == compute.STOP
