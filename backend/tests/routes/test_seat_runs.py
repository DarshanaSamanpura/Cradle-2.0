"""Every agent run, recorded (CRADLE-DECISIONS.md #89). AP Payment Preparation
works under Alice; Bob manages nothing of hers. A wake runs a scripted handler
that makes one model round through the counting client and one tool call through
the gate, the way the reference handler does."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from hippodb_agent.core.llm import LlmResponse

from agent.chat import ChatTarget
from agent.runtime import session as session_mod
from agent.runtime.chat_handler import SdkChatHandler
from agent.runtime.metering import MeteredLlm
from agent.seats import runs
from agent.seats.runtime import SeatRuntime, SeatWork, Wake, install_handler
from agent.settings import Settings
from tests.routes.test_authz_routes import _sql
from tests.runtime.fakes import FakeHippo, ScriptedLlm


class _Counted:
    """A model that reports 100 tokens in and 20 out each round."""

    def chat(self, *_args: Any, **_kwargs: Any) -> LlmResponse:
        return LlmResponse(text="ok", stop_reason="end_turn", input_tokens=100, output_tokens=20)


def _working(work: SeatWork) -> None:
    MeteredLlm(_Counted()).chat("system", [], [])
    assert work.call("prepare_payment_run", total=100).ok


def _failing(_work: SeatWork) -> None:
    raise RuntimeError("the model provider is down")


@pytest.fixture
def runtime(inbox_org: dict[str, Any]) -> Iterator[SeatRuntime]:
    yield SeatRuntime(inbox_org["adapter"], cast(Any, None), workers=0)
    install_handler(None)


def _wake(org: dict[str, Any], key: str, case: str) -> Wake:
    seat = org["payments"]
    return Wake(seat["id"], seat["agent_id"], key, case, case.split(":")[-1], "corr-1")


def _runs(c: TestClient, auth: dict[str, str], seat_id: str) -> list[dict[str, Any]]:
    response = c.get(f"/api/org/agents/{seat_id}/runs", headers=auth)
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def test_each_wake_leaves_a_run_with_its_trigger_and_what_it_used(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    install_handler(_working)
    for key, case in (("example_invoice.ingested", "example_invoice:1"),
                      ("schedule.due", "org_schedule:2"), ("sweep:example_unpaid", "x:3")):
        assert runtime.process(_wake(inbox_org, key, case))

    newest_first = _runs(c, alice, seat["id"])
    assert [r["trigger"] for r in newest_first] == ["sweep", "schedule", "event"]
    event = newest_first[-1]
    assert (event["event_key"], event["case_ref"], event["correlation_id"]) == (
        "example_invoice.ingested", "example_invoice:1", "corr-1")
    assert {(r["outcome"], r["llm_rounds"], r["tokens_in"], r["tokens_out"], r["tool_calls"],
             r["writes"]) for r in newest_first} == {("done", 1, 100, 20, 1, 1)}
    assert all(r["finished_at"] for r in newest_first)


def test_a_failing_or_timed_out_run_says_so(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    install_handler(_failing)
    with pytest.raises(RuntimeError):
        runtime.process(_wake(inbox_org, "example_invoice.ingested", "example_invoice:1"))

    def timing_out(_work: SeatWork) -> None:
        meter = runs.current()
        assert meter is not None
        meter.timed_out = True

    install_handler(timing_out)
    runtime.process(_wake(inbox_org, "example_invoice.ingested", "example_invoice:2"))
    assert [r["outcome"] for r in _runs(c, alice, seat["id"])] == ["timed_out", "failed"]


def test_a_chat_turn_with_the_seat_is_a_run(
    per_user_client: TestClient, inbox_org: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hippodb_agent.memory.client as client_mod

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    llm = ScriptedLlm(("prepare_payment_run", {"total": 100}), "Prepared.")
    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    monkeypatch.setattr(session_mod, "build_llm", lambda _s, _m="": llm)
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    target = ChatTarget(seat["id"], seat["agent_id"], "AP Payment Preparation", "Prepare runs.",
                        "acme_seat_payments", inbox_org["adapter"])

    async def talk() -> str:
        handler = SdkChatHandler(Settings())
        return "".join([x async for x in handler.respond("prepare one", "alice", target)
                        if isinstance(x, str)])

    asyncio.run(talk())

    [run] = _runs(c, alice, seat["id"])
    assert (run["trigger"], run["outcome"], run["llm_rounds"], run["tool_calls"],
            run["writes"]) == ("chat", "done", 2, 1, 1)


def test_activity_sums_runs_by_day_and_trigger_for_the_manager_only(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
) -> None:
    c, people, seat = per_user_client, inbox_org["people"], inbox_org["payments"]
    install_handler(_working)
    for n in range(2):
        runtime.process(_wake(inbox_org, "example_invoice.ingested", f"example_invoice:{n}"))
    runtime.process(_wake(inbox_org, "schedule.due", "org_schedule:9"))

    body = c.get(f"/api/org/agents/{seat['id']}/activity?days=1", headers=people["alice"]).json()
    by_trigger = {row["trigger"]: row for row in body["by_day"]}
    assert (by_trigger["event"]["runs"], by_trigger["event"]["tokens_in"],
            by_trigger["event"]["writes"]) == (2, 200, 2)
    assert by_trigger["schedule"]["runs"] == 1

    assert c.get(f"/api/org/agents/{seat['id']}/activity", headers=people["bob"]).status_code == 403
    assert c.get(f"/api/org/agents/{seat['id']}/runs", headers=people["bob"]).status_code == 403
    assert c.get(f"/api/org/agents/{seat['id']}/activity?days=91",
                 headers=people["alice"]).status_code == 422


def test_old_runs_are_forgotten(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
    postgres_url: str,
) -> None:
    install_handler(_working)
    runtime.process(_wake(inbox_org, "example_invoice.ingested", "example_invoice:1"))
    runtime.process(_wake(inbox_org, "example_invoice.ingested", "example_invoice:2"))
    _sql(postgres_url, "UPDATE seat_runs SET started_at = now() - interval '40 days' "
         "WHERE case_ref = 'example_invoice:1' RETURNING 1")

    assert runs.purge(30) == 1
    assert [r["case_ref"] for r in _runs(per_user_client, inbox_org["people"]["alice"],
                                         inbox_org["payments"]["id"])] == ["example_invoice:2"]


def test_triggers_are_read_from_the_wake_key() -> None:
    assert [runs.trigger_of(k) for k in ("schedule.due", "sweep:p", "invoice.filed")] == [
        "schedule", "sweep", "event"]


def test_a_chat_run_over_agui_keeps_its_thread_and_run(
    per_user_client: TestClient, inbox_org: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
    postgres_url: str,
) -> None:
    import hippodb_agent.memory.client as client_mod

    from agent.chat import ChatRun

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    monkeypatch.setattr(session_mod, "build_llm", lambda _s, _m="": ScriptedLlm("Hello."))
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    seat = inbox_org["payments"]
    target = ChatTarget(seat["id"], seat["agent_id"], "AP Payment Preparation", "Prepare runs.",
                        "acme_seat_payments", inbox_org["adapter"])

    async def talk() -> None:
        handler = SdkChatHandler(Settings())
        _ = [x async for x in handler.respond("hi", None, target,
                                              ChatRun("thread-7", "run-7"))]

    asyncio.run(talk())
    [run] = _sql(postgres_url, "SELECT agui_thread_id, agui_run_id, outcome FROM seat_runs "
                               "WHERE seat_id = %s", seat["id"])
    assert (run["agui_thread_id"], run["agui_run_id"], run["outcome"]) == (
        "thread-7", "run-7", "done")
