"""A buddy consults the Screen Assistant (CRADLE-DECISIONS.md #115) — through the
reference chat handler with a scripted model, and as the AG-UI run the person gets.

One scripted model answers both: the buddy's first round asks the Screen Assistant,
the Screen Assistant's turn runs inside that call, then the buddy goes on."""

from __future__ import annotations

from typing import Any

import pytest

from agent.agui.events import run_events
from agent.chat import ChatRun, ChatTarget, StreamEvent
from agent.runtime import consult_tool
from agent.runtime.chat_handler import SdkChatHandler
from agent.screens import fills
from agent.settings import Settings
from tests.agui.verify import verify
from tests.runtime.fakes import FakeAdapter, ScriptedLlm
from tests.runtime.test_chat_handler import (  # noqa: F401 — the fixtures
    _FORM,
    ASKER,
    _screen,
    example_form,
    llm,
)

ASK = consult_tool.NAME
RUN = ChatRun(thread_id="t-1", run_id="r-1", message_id="m-1")


def _buddy(consult: ChatTarget | None) -> ChatTarget:
    adapter = FakeAdapter()
    adapter.real = True
    return ChatTarget(seat_id="seat-b", agent_id="agent-b", title="u1's assistant",
                      job="u1's personal assistant.", fabric="acme_seat_b", adapter=adapter,
                      requester=ASKER, buddy=True, consult=consult)


async def _events(handler: SdkChatHandler, text: str, target: ChatTarget) -> list[dict[str, Any]]:
    events = [e.model_dump(mode="json", by_alias=True, exclude_none=True)
              async for e in run_events(handler.respond(text, "u1", target, RUN), RUN)]
    verify(events)
    return events


def _of(events: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [e for e in events if e["type"] == kind]


@pytest.mark.asyncio
async def test_the_screen_assistant_answers_the_person_attributed_then_the_buddy_goes_on(
    llm: dict[str, Any],  # noqa: F811
) -> None:
    llm["llm"] = ScriptedLlm((ASK, {}), "Open Parts from the menu, then New part.",
                             "Anything else?")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    events = await _events(handler, "How do I add a part?",
                           _buddy(_screen(FakeAdapter())))

    [call] = [e for e in _of(events, "TOOL_CALL_START") if e["toolCallName"] == ASK]
    [started] = _of(events, "SUBAGENT_STARTED")
    assert (started["name"], started["parentToolCallId"]) == ("Screen Assistant",
                                                              call["toolCallId"])
    run = started["subagentRunId"]
    by_it = [e["delta"] for e in _of(events, "TEXT_MESSAGE_CONTENT")
             if e.get("subagentRunId") == run]
    by_buddy = [e["delta"] for e in _of(events, "TEXT_MESSAGE_CONTENT")
                if "subagentRunId" not in e]
    assert "".join(by_it) == "Open Parts from the menu, then New part."
    assert "".join(by_buddy) == "Anything else?"
    assert [e["subagentRunId"] for e in _of(events, "SUBAGENT_FINISHED")] == [run]
    assert [e["content"] for e in _of(events, "TOOL_CALL_RESULT")
            if e["toolCallId"] == call["toolCallId"]] == ["done"]

    seen = llm["llm"]
    buddy_turn, asked = seen.seen_messages[0][-1]["content"], seen.seen_messages[1][-1]
    assert "/estimates/12" in buddy_turn and "How do I add a part?" in buddy_turn
    assert asked["content"].endswith("The person's message:\nHow do I add a part?")  # as is
    assert "Screen Assistant" in seen.seen_systems[1]  # its own prompt, as itself
    told = str(seen.seen_messages[2][-1])
    assert "screen_assistant_said" in told and "Open Parts from the menu" in told


@pytest.mark.asyncio
async def test_the_note_is_a_labelled_line_after_the_persons_words(
    llm: dict[str, Any],  # noqa: F811
) -> None:
    llm["llm"] = ScriptedLlm((ASK, {"note": "only the VAT field"}), "It is 15%.", "")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _events(handler, "What goes here, and remind me tomorrow",
                  _buddy(_screen(FakeAdapter())))
    asked = llm["llm"].seen_messages[1][-1]["content"]
    assert asked.endswith("What goes here, and remind me tomorrow\n\n"
                          f"{consult_tool.NOTE_LINE}\nonly the VAT field")


@pytest.mark.asyncio
async def test_once_per_message(llm: dict[str, Any]) -> None:  # noqa: F811
    llm["llm"] = ScriptedLlm((ASK, {}), "First answer.", (ASK, {}), "Done.")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    events = await _events(handler, "help", _buddy(_screen(FakeAdapter())))
    assert len(_of(events, "SUBAGENT_STARTED")) == 1
    assert consult_tool.ONCE.split(" — ")[0] in str(llm["llm"].seen_messages[-1][-1])


@pytest.mark.asyncio
async def test_with_no_screen_there_is_nobody_to_ask(llm: dict[str, Any]) -> None:  # noqa: F811
    llm["llm"] = ScriptedLlm((ASK, {}), "I'll answer myself.")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    events = await _events(handler, "help", _buddy(None))
    assert not _of(events, "SUBAGENT_STARTED")
    assert ASK in llm["llm"].seen_tools[0]  # a buddy always has it — it says why not
    assert consult_tool.NO_SCREEN.split(" — ")[0] in str(llm["llm"].seen_messages[-1][-1])


@pytest.mark.asyncio
async def test_a_fill_the_screen_assistant_makes_reaches_the_screen_as_its_own(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    example_form: None,  # noqa: F811
) -> None:
    recorded: list[fills.FillScope] = []

    def record(turn: fills.FillScope, _kept: dict[str, Any]) -> str:
        recorded.append(turn)
        return "fill-1"

    monkeypatch.setattr(fills, "record", record)
    llm["llm"] = ScriptedLlm((ASK, {}), ("fill_form", {"fields": {
        "labour_hours": {"value": 1.5, "source": "the labour list"}}}),
        "I filled the labour hours.", "")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    events = await _events(handler, "Fill it",
                           _buddy(_screen(FakeAdapter(), _FORM, "example_estimate")))

    [run] = [e["subagentRunId"] for e in _of(events, "SUBAGENT_STARTED")]
    [fill] = [e for e in _of(events, "TOOL_CALL_START") if e["toolCallName"] == "fill_form"]
    assert fill["subagentRunId"] == run and fill["toolCallId"] == "fill-1"
    [turn] = recorded
    assert (turn.seat_id, turn.requested_by) == ("seat-sa", "u1")  # the person's fill


@pytest.mark.asyncio
async def test_a_screen_assistant_that_cannot_answer_is_a_subagent_error(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    from agent.seats import control

    stop = control.Stop("seat", "maintenance", "admin@example.com", __import__(
        "datetime").datetime(2026, 11, 4))
    monkeypatch.setattr(control, "stopped",
                        lambda seat: stop if seat == "seat-sa" else None)
    llm["llm"] = ScriptedLlm((ASK, {}), "It is paused, so here is what I know.")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    events = await _events(handler, "help", _buddy(_screen(FakeAdapter())))
    [error] = _of(events, "SUBAGENT_ERROR")
    assert error["code"] == "stopped" and "maintenance" in error["message"]
    assert events[-1]["type"] == "RUN_FINISHED"  # the buddy's run goes on
    assert "could not answer" in str(llm["llm"].seen_messages[-1][-1])


def test_what_the_screen_assistant_reads_is_the_persons_words_then_the_note() -> None:
    assert consult_tool.asked("hi", None) == "hi"
    assert consult_tool.asked("hi", "  ") == "hi"
    assert consult_tool.asked("hi", "the VAT") == f"hi\n\n{consult_tool.NOTE_LINE}\nthe VAT"


def test_an_unknown_consult_event_is_ignored() -> None:
    from agent.agui.events import RunEvents
    from agent.chat import CONSULT_CHUNK

    assert RunEvents(RUN).event(StreamEvent(CONSULT_CHUNK, {"subagent_run_id": "x",
                                                            "chunk": "hi"})) == []
