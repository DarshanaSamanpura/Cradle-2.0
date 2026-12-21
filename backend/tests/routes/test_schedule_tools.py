"""Agents managing their own schedules in chat — toolkits/schedules.py and the
``AGENT_SCHEDULING`` switch (CRADLE-DECISIONS.md #56).

The fixture AP chart's AP Chasing agent seat, under Alice, with nothing about
schedules delegated to it.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz.decisions import AGENT_SCHEDULING
from agent.chat import ChatTarget
from agent.runtime import session as session_mod
from agent.runtime.chat_handler import SdkChatHandler
from agent.runtime.tools import GatedTool
from agent.server import create_app
from agent.services import org_schedules
from agent.settings import Settings
from agent.toolkits.schedules import SCHEDULE_TOOLS
from tests.runtime.fakes import FakeHippo, ScriptedLlm

NAMES = {"schedule_my_work", "list_my_schedules", "change_my_schedule", "delete_my_schedule"}
REMINDER = {"instruction": "Remind Alice to call the customer about job 2231",
            "at": "2099-01-01T16:00", "timezone": "Asia/Colombo"}


def _agent(org: dict[str, Any]) -> Any:
    return org["adapter"].principal(org["chasing"]["agent_id"])


def _call(org: dict[str, Any], tool: str, **args: Any) -> Any:
    return org["adapter"].call(_agent(org), tool, args)


def test_the_model_never_sees_a_seat() -> None:
    assert {t.name for t in SCHEDULE_TOOLS} == NAMES
    for tool in SCHEDULE_TOOLS:
        assert tool.parameters is not None
        assert "seat_id" not in tool.parameters["properties"]
        assert GatedTool(tool, lambda *_: None).input_schema == dict(tool.parameters)


def test_every_agent_is_offered_them_with_nothing_delegated(inbox_org: dict[str, Any]) -> None:
    offered = {t.name for t in inbox_org["adapter"].tools(_agent(inbox_org))}
    assert NAMES <= offered and "ask_owner" in offered


def test_an_agent_manages_its_own_schedule_through_the_tools(
        inbox_org: dict[str, Any]) -> None:
    made = _call(inbox_org, "schedule_my_work", **REMINDER)
    assert made.ok, made
    assert made.result["seat_id"] == inbox_org["chasing"]["id"]
    assert made.result["next_runs"] == ["2099-01-01T10:30:00+00:00"]
    listed = _call(inbox_org, "list_my_schedules")
    assert [s["id"] for s in listed.result["items"]] == [made.result["id"]]
    changed = _call(inbox_org, "change_my_schedule", schedule_id=made.result["id"],
                    at="2099-01-01T17:00")
    assert changed.ok and changed.result["next_runs"] == ["2099-01-01T11:30:00+00:00"]
    assert _call(inbox_org, "delete_my_schedule", schedule_id=made.result["id"]).ok
    assert _call(inbox_org, "list_my_schedules").result == {"items": [], "next_cursor": None}


@pytest.mark.parametrize(("tool", "args", "reason"), [
    ("schedule_my_work", {**REMINDER, "seat_id": "someone-else"}, "unknown arguments: seat_id"),
    ("schedule_my_work", {"at": "2099-01-01T16:00"}, "instruction is required"),
    ("list_my_schedules", {"seat_id": "x"}, "unknown arguments"),
    ("change_my_schedule", {"at": "2099-01-01T16:00"}, "schedule_id is required"),
    ("delete_my_schedule", {}, "schedule_id is required"),
])
def test_what_the_model_may_not_say(inbox_org: dict[str, Any], tool: str,
                                    args: dict[str, Any], reason: str) -> None:
    refused = _call(inbox_org, tool, **args)
    assert (refused.ok, refused.error) == (False, "invalid") and reason in (refused.detail or "")


def test_a_bad_rule_comes_back_to_the_model_with_the_reason(inbox_org: dict[str, Any]) -> None:
    refused = _call(inbox_org, "schedule_my_work", instruction="x", rrule="FREQ=MINUTELY")
    assert (refused.ok, refused.error) == (False, "invalid") and "by the minute" in refused.detail


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> dict[str, ScriptedLlm]:
    import hippodb_agent.memory.client as client_mod

    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    box = {"llm": ScriptedLlm()}

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    monkeypatch.setattr(session_mod, "build_llm", lambda _s, model="": box["llm"])
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    return box


@pytest.mark.asyncio
async def test_remind_me_at_16_in_chat_schedules_the_agents_own_work(
        inbox_org: dict[str, Any], llm: dict[str, ScriptedLlm]) -> None:
    llm["llm"] = ScriptedLlm(("schedule_my_work", REMINDER),
                             "Done — I'll remind you on 1 January 2099 at 16:00 Colombo time.")
    chasing = inbox_org["chasing"]
    target = ChatTarget(seat_id=chasing["id"], agent_id=chasing["agent_id"],
                        title="AP Chasing", job="Chases suppliers.", fabric="test_chasing",
                        adapter=inbox_org["adapter"])
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    reply = "".join([c async for c in handler.respond("Remind me at 16:00 to call about job "
                                                      "2231", "alice", target)
                     if isinstance(c, str)])
    assert "16:00" in reply
    assert NAMES <= set(llm["llm"].seen_tools[0])
    assert "schedule_my_work" in llm["llm"].seen_systems[0]
    agent = _agent(inbox_org)
    [schedule] = org_schedules.list_schedules(agent, chasing["id"])["items"]
    assert schedule["instruction"] == REMINDER["instruction"]


@pytest.fixture
def scheduling_reset() -> Iterator[None]:
    yield
    from agent.authz.decisions import set_agent_scheduling

    set_agent_scheduling(True)


def test_the_switch_is_set_from_settings_at_startup(per_user_settings: Settings,
                                                    scheduling_reset: None) -> None:
    from agent.authz import decisions

    with TestClient(create_app(per_user_settings.model_copy(update={"agent_scheduling": False}))):
        assert decisions.agent_always() == decisions.AGENT_INBOX | decisions.AGENT_WORK
    with TestClient(create_app(per_user_settings)):
        assert decisions.agent_always() == (
            decisions.AGENT_INBOX | decisions.AGENT_WORK | AGENT_SCHEDULING)
