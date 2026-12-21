"""One agent turn through the real SDK agent, with the LLM and HippoDb faked."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest
from hippodb_agent.exceptions import FabricNotFoundError

from agent.authz import Principal
from agent.runtime import session as session_mod
from agent.runtime.session import (
    MEMORY_RECREATED,
    TIMED_OUT,
    SessionSpec,
    Turn,
    ensure_fabric,
    open_session,
    run_turn,
)
from agent.runtime.tools import GatedTool
from agent.settings import Settings
from agent.tools import CustomTool
from tests.runtime.fakes import FakeAdapter, FakeHippo, ScriptedLlm


def lookup_invoice(principal: Principal, invoice_id: str) -> dict[str, Any]:
    return {}


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Fake HippoDb and a scriptable LLM; the seed load is skipped."""
    import hippodb_agent.memory.client as client_mod

    FakeHippo.instances.clear()
    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    box: dict[str, Any] = {"llm": ScriptedLlm("hello"), "models": []}

    def fake_build_llm(_settings: Settings, model: str = "") -> ScriptedLlm:
        box["models"].append(model)
        return box["llm"]

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    monkeypatch.setattr(session_mod, "build_llm", fake_build_llm)
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    return box


def _gated(adapter: FakeAdapter) -> GatedTool:
    tool = CustomTool("lookup_invoice", "Look up one invoice by id.", lookup_invoice)
    return GatedTool(tool, lambda name, args: adapter.call("principal:agent-1", name, args))


async def _collect(session: Any, settings: Settings, text: str) -> str:
    return "".join([c async for c in run_turn(session, settings, Turn(text, "conv-1"))
                    if isinstance(c, str)])


@pytest.mark.asyncio
async def test_the_model_calls_a_gated_tool_as_the_agent_and_answers(
    wired: dict[str, Any],
) -> None:
    wired["llm"] = ScriptedLlm(("lookup_invoice", {"invoice_id": "4471"}),
                               "Invoice 4471 is matched.")
    adapter, settings = FakeAdapter(), Settings()
    session = await open_session(settings, SessionSpec("acme_seat_1", "You are X.",
                                                       [_gated(adapter)]))

    reply = await _collect(session, settings, "Is invoice 4471 matched?")

    assert reply == "Invoice 4471 is matched."
    assert adapter.calls == [("principal:agent-1", "lookup_invoice", {"invoice_id": "4471"})]
    # Business tools are discovery-gated: the model sees one once HippoDb ranks it
    # for the message, and can always ask for more through the escape hatch.
    assert "lookup_invoice" in session.agent.registry
    offered = wired["llm"].seen_tools[0]
    assert "memory_think" in offered and "discover_more_tools" in offered
    assert not any(n.startswith(("os_", "calc_")) for n in offered)
    assert "You are X." in wired["llm"].seen_systems[0]


@pytest.mark.asyncio
async def test_the_session_writes_the_conversation_log_and_binds_its_fabric(
    wired: dict[str, Any],
) -> None:
    session = await open_session(Settings(), SessionSpec("acme_user_7", "p"))
    hippo = FakeHippo.instances[-1]
    assert hippo.fabric == "acme_user_7" and session.fabric == "acme_user_7"
    assert "create_fabric" in hippo.calls
    # BaseAgent writes conversation_log only when it has a manifest_fn (CLAUDE.md, Memory).
    assert session.agent._manifest_fn == hippo.manifest
    assert session.tool_names == frozenset()
    assert wired["models"] == [""]  # the agent default: routing or MODEL


@pytest.mark.asyncio
async def test_a_streamed_reply_arrives_in_pieces(wired: dict[str, Any]) -> None:
    wired["llm"] = ScriptedLlm("one two three")
    settings = Settings(enable_streaming=True)
    session = await open_session(settings, SessionSpec("f", "p"))
    chunks = [c async for c in run_turn(session, settings, Turn("hi", "c"))]
    assert len(chunks) == 3
    assert "".join(chunks).strip() == "one two three"
    assert session.agent.event_queue is None  # detached after the turn


@pytest.mark.asyncio
async def test_a_hung_turn_ends_with_a_message_not_a_hang(wired: dict[str, Any]) -> None:
    class Slow(ScriptedLlm):
        def chat(self, *args: Any, **kwargs: Any) -> Any:
            time.sleep(0.5)
            return super().chat(*args, **kwargs)

    wired["llm"] = Slow("late")
    settings = Settings()
    session = await open_session(settings, SessionSpec("f", "p"))
    chunks = [c async for c in run_turn(session, settings, Turn("hi", "c", timeout=0.05))]
    assert chunks == [TIMED_OUT]


@pytest.mark.asyncio
async def test_a_vanished_fabric_is_recreated_and_the_person_told(
    wired: dict[str, Any],
) -> None:
    class Gone(ScriptedLlm):
        def chat(self, *args: Any, **kwargs: Any) -> Any:
            raise FabricNotFoundError("f")

    wired["llm"] = Gone()
    settings = Settings()
    session = await open_session(settings, SessionSpec("f", "p"))
    hippo = FakeHippo.instances[-1]
    before = hippo.calls.count("create_fabric")
    chunks = [c async for c in run_turn(session, settings, Turn("hi", "c"))]
    assert chunks == [MEMORY_RECREATED]
    assert hippo.calls.count("create_fabric") == before + 1


@pytest.mark.asyncio
async def test_building_a_session_is_bounded(wired: dict[str, Any],
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow_seed(_settings: Settings, _fabric: str) -> None:
        await asyncio.sleep(1)

    monkeypatch.setattr(session_mod, "_seed_once", slow_seed)
    with pytest.raises(TimeoutError):
        await open_session(Settings(sdk_init_timeout_s=0.05), SessionSpec("f", "p"))


@pytest.mark.asyncio
async def test_an_existing_fabric_is_not_an_error() -> None:
    class Exists(FakeHippo):
        async def create_fabric(self) -> None:
            raise RuntimeError("409 fabric exists")

    await ensure_fabric(Exists(fabric="f"), "f")  # no raise


@pytest.mark.asyncio
async def test_a_fabric_is_seeded_once_per_process_and_a_failure_does_not_stop_the_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scripts import seed_load

    calls: list[str | None] = []

    def fake_run(_settings: Settings, **kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs.get("fabric"))
        if kwargs.get("fabric") == "broken":
            raise RuntimeError("hippodb down")
        return {"loaded": 3}

    monkeypatch.setattr(seed_load, "run", fake_run)
    monkeypatch.setattr(session_mod, "_seeded", set())
    for fabric in ("seat_a", "seat_a", "broken"):
        await session_mod._seed_once(Settings(), fabric)
    assert calls == ["seat_a", "broken"]
    assert session_mod._seeded == {"seat_a"}


@pytest.mark.asyncio
async def test_a_seeding_that_outlasts_the_build_is_joined_not_repeated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A slow first seeding times the build out but keeps going; opens in the
    meantime wait for it instead of starting another, and it is recorded when it
    ends (CRADLE-DECISIONS.md #83, the pilot's F42)."""
    import threading

    from scripts import seed_load

    release, calls = threading.Event(), []

    def slow_run(_settings: Settings, **kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs.get("fabric"))
        release.wait(5)
        return {"loaded": 19}

    monkeypatch.setattr(seed_load, "run", slow_run)
    monkeypatch.setattr(session_mod, "_seeded", set())
    monkeypatch.setattr(session_mod, "_seeding", {})
    for _ in range(2):  # two wakes of the seat, each building past its timeout
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(session_mod._seed_once(Settings(), "seat_s"), 0.05)
    together = [asyncio.create_task(session_mod._seed_once(Settings(), "seat_s"))
                for _ in range(3)]
    await asyncio.sleep(0.05)
    assert calls == ["seat_s"] and "seat_s" not in session_mod._seeded

    release.set()
    await asyncio.gather(*together)
    await session_mod._seed_once(Settings(), "seat_s")
    assert calls == ["seat_s"]
    assert session_mod._seeded == {"seat_s"} and session_mod._seeding == {}


@pytest.mark.asyncio
async def test_a_failed_seeding_is_tried_again_by_the_next_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scripts import seed_load

    outcomes = iter([RuntimeError("hippodb down"), {"loaded": 3}])

    def flaky_run(_settings: Settings, **_kwargs: Any) -> dict[str, Any]:
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(seed_load, "run", flaky_run)
    monkeypatch.setattr(session_mod, "_seeded", set())
    monkeypatch.setattr(session_mod, "_seeding", {})
    await session_mod._seed_once(Settings(), "seat_f")
    assert session_mod._seeded == set() and session_mod._seeding == {}
    await session_mod._seed_once(Settings(), "seat_f")
    assert session_mod._seeded == {"seat_f"}


@pytest.mark.asyncio
async def test_every_turn_tells_the_model_the_organizations_time(
    wired: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A kept session never reads a stale time: the prompt is built once, the
    time is filled in on every turn (CRADLE-DECISIONS.md #72)."""
    from agent import business_time
    from agent.runtime.prompts import NOW

    business_time.configure("Asia/Colombo")
    times = iter(["Monday 12 October 2026, 23:59 (Asia/Colombo)",
                  "Tuesday 13 October 2026, 00:01 (Asia/Colombo)"])
    monkeypatch.setattr(business_time, "describe_now", lambda: next(times))
    wired["llm"] = ScriptedLlm("one", "two")
    settings = Settings()
    session = await open_session(settings, SessionSpec("acme_seat_1", "You are X." + NOW))

    await _collect(session, settings, "hi")
    await _collect(session, settings, "and now?")

    first, second = wired["llm"].seen_systems[0], wired["llm"].seen_systems[-1]
    assert "It is Monday 12 October 2026, 23:59 (Asia/Colombo)." in first
    assert "It is Tuesday 13 October 2026, 00:01 (Asia/Colombo)." in second
    assert "is Asia/Colombo time" in second and "{" not in second.split("## Now")[1]


class _Sections:
    """A per-turn provider whose answers change, or fail, between turns."""

    keys = ("authority",)

    def __init__(self, *answers: str | Exception) -> None:
        self._answers = iter(answers)

    def __call__(self) -> dict[str, str]:
        answer = next(self._answers)
        if isinstance(answer, Exception):
            raise answer
        return {"authority": answer}


async def test_a_kept_session_reads_its_per_turn_sections_afresh(
    wired: dict[str, Any],
) -> None:
    """The authority is filled on every turn, braces in it left alone, and a
    provider that fails leaves a marker, not a broken turn (CRADLE-DECISIONS.md #86)."""
    wired["llm"] = ScriptedLlm("one", "two", "three")
    settings = Settings()
    spec = SessionSpec("acme_seat_1", "You are X.\n## What you may do\n{authority}\n",
                       context=_Sections("- send: Limit: up to {500}", "- read only",
                                         RuntimeError("database down")))
    session = await open_session(settings, spec)

    await _collect(session, settings, "hi")
    await _collect(session, settings, "again")
    third = await _collect(session, settings, "and again")

    first, second, last = wired["llm"].seen_systems
    assert "- send: Limit: up to {500}" in first
    assert "- read only" in second and "send" not in second
    assert session_mod.UNAVAILABLE in last and third == "three"
