"""A chat handler's stream as one AG-UI run (CRADLE-DECISIONS.md #112): in order,
refusals and failures as ``RUN_ERROR``, other stream events as ``CUSTOM``."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from ag_ui.encoder import EventEncoder

from agent.agui.activity import FILL_TOOL, label
from agent.agui.events import FAILED, SENT_TO_SCREEN, run_events
from agent.chat import FILL, RAISED, TOOL_ENDED, TOOL_STARTED, ChatRun, Refusal, StreamEvent
from tests.agui.verify import text_of, tool_calls, verify

THREAD = ChatRun("thread-1", "run-1")


async def _events(*chunks: str | StreamEvent | Exception) -> list[dict[str, Any]]:
    async def stream() -> AsyncIterator[str | StreamEvent]:
        for chunk in chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk

    encoder = EventEncoder()
    return [json.loads(encoder.encode(e)[len("data:"):])
            async for e in run_events(stream(), THREAD)]


@pytest.mark.asyncio
async def test_a_reply_is_one_text_message_inside_one_run() -> None:
    events = await _events("Hello", "", " there")
    verify(events)
    assert [e["type"] for e in events] == [
        "RUN_STARTED", "TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_END", "RUN_FINISHED"]
    assert (events[0]["threadId"], events[0]["runId"]) == ("thread-1", "run-1")
    assert events[1]["role"] == "assistant"
    assert text_of(events) == "Hello there"


@pytest.mark.asyncio
async def test_a_turn_with_nothing_said_still_starts_and_finishes() -> None:
    events = await _events()
    verify(events)
    assert [e["type"] for e in events] == ["RUN_STARTED", "RUN_FINISHED"]


@pytest.mark.parametrize("code", ["stopped", "budget", "timeout", "unavailable"])
@pytest.mark.asyncio
async def test_a_refusal_ends_the_run_with_an_error_carrying_its_code(code: str) -> None:
    events = await _events("Partly", Refusal("I am stopped.", code), "never sent")
    verify(events)
    assert events[-1] == {"type": "RUN_ERROR", "message": "I am stopped.", "code": code}
    assert text_of(events) == "Partly"


@pytest.mark.asyncio
async def test_a_failing_turn_ends_with_an_error_that_does_not_leak_the_exception() -> None:
    events = await _events("Partly", RuntimeError("password=hunter2"))
    verify(events)
    assert events[-1] == {"type": "RUN_ERROR", "message": FAILED, "code": "failed"}
    assert "hunter2" not in json.dumps(events)


@pytest.mark.asyncio
async def test_other_stream_events_go_out_as_custom_events() -> None:
    events = await _events("Noted.", StreamEvent("note", {"id": "n1"}))
    verify(events)
    [custom] = [e for e in events if e["type"] == "CUSTOM"]
    assert custom == {"type": "CUSTOM", "name": "cradle.note", "value": {"id": "n1"}}


def _started(name: str) -> StreamEvent:
    return StreamEvent(TOOL_STARTED, {"name": name})


def _ended(name: str, ok: bool = True) -> StreamEvent:
    return StreamEvent(TOOL_ENDED, {"name": name, "ok": ok})


@pytest.mark.asyncio
async def test_a_tool_is_a_tool_call_with_its_status_and_no_data() -> None:
    events = await _events("Let me look.", _started("search_documents"),
                           _ended("search_documents"), _started("read_invoice"),
                           _ended("read_invoice", ok=False), "It is open.")
    verify(events)
    starts = tool_calls(events, "START")
    assert [(e["toolCallName"], e["metadata"]) for e in starts] == [
        ("search_documents", {"status": "Searching documents"}),
        ("read_invoice", {"status": "Read invoice"})]
    assert not tool_calls(events, "ARGS")
    assert [e["content"] for e in tool_calls(events, "RESULT")] == ["done", "failed"]
    # Text before and after a tool call are two messages.
    assert sum(e["type"] == "TEXT_MESSAGE_START" for e in events) == 2
    assert text_of(events) == "Let me look.It is open."


@pytest.mark.asyncio
async def test_a_tool_still_running_when_the_run_ends_is_ended_with_it() -> None:
    finished = await _events(_started("read_invoice"))
    verify(finished)
    failed = await _events(_started("read_invoice"), Refusal("Stopped.", "stopped"))
    verify(failed)
    assert failed[-2]["type"] == "TOOL_CALL_END"


FILL_BODY = {"fill_id": "fill-1", "form_id": "estimate",
             "fields": {"labour_hours": {"value": 1.5, "source": "the labour list"}}}


@pytest.mark.asyncio
async def test_a_fill_is_the_whole_fill_form_tool_call_under_its_fill_id() -> None:
    events = await _events("Filling.", _started(FILL_TOOL), StreamEvent(FILL, FILL_BODY),
                           _ended(FILL_TOOL), "Done.")
    verify(events)
    [start] = tool_calls(events, "START")
    assert (start["toolCallId"], start["toolCallName"]) == ("fill-1", "fill_form")
    [args] = tool_calls(events, "ARGS")
    assert json.loads(args["delta"]) == FILL_BODY
    [result] = tool_calls(events, "RESULT")
    assert result["content"] == SENT_TO_SCREEN
    assert len(tool_calls(events, "END")) == 1  # the SDK's own fill_form events add none


def test_the_fill_tool_is_named_as_the_runtime_names_it() -> None:
    from agent.runtime.fill_tool import NAME

    assert FILL_TOOL == NAME


@pytest.mark.parametrize(("tool", "status"), [
    ("memory_remember", "Checking memory"), ("read_document", "Reading a document"),
    ("prepare_payment_run", "Prepare payment run"), ("", "Working")])
def test_a_status_line_comes_from_the_tools_name(tool: str, status: str) -> None:
    assert label(tool) == status


def test_a_refusal_is_still_text_to_everything_else() -> None:
    said = Refusal("Out of budget.", "budget")
    assert said == "Out of budget."
    assert isinstance(said, str)
    assert "".join(["a ", said]) == "a Out of budget."


@pytest.mark.asyncio
async def test_a_turn_that_raised_items_ends_waiting_on_those_the_person_decides() -> None:
    from ag_ui.core import Interrupt

    asked: list[list[str]] = []

    async def waiting_on(items: list[str]) -> list[Interrupt]:
        asked.append(items)
        return [Interrupt(id=items[0], reason="confirmation", message="Release run 42?")]

    async def stream() -> AsyncIterator[str | StreamEvent]:
        yield "It needs your approval."
        yield StreamEvent(RAISED, {"items": ["item-1", "item-2"]})

    encoder = EventEncoder()
    events = [json.loads(encoder.encode(e)[len("data:"):])
              async for e in run_events(stream(), THREAD, waiting_on)]
    verify(events)
    assert asked == [["item-1", "item-2"]]
    assert events[-1]["outcome"] == {"type": "interrupt", "interrupts": [
        {"id": "item-1", "reason": "confirmation", "message": "Release run 42?"}]}


@pytest.mark.asyncio
async def test_a_turn_that_raised_nothing_is_not_asked_about() -> None:
    async def waiting_on(_items: list[str]) -> list[Any]:
        raise AssertionError("not asked")

    async def stream() -> AsyncIterator[str | StreamEvent]:
        yield "Done."

    events = [e async for e in run_events(stream(), THREAD, waiting_on)]
    assert events[-1].outcome is None
