"""AG-UI's ordering rules, checked on a decoded event stream — the rules
``@ag-ui/client`` enforces, so a stream this accepts is one the client reads.

- ``RUN_STARTED`` first; exactly one ``RUN_FINISHED`` or ``RUN_ERROR``, last.
- A text message is ``START`` → one or more non-empty ``CONTENT`` → ``END``, by id;
  content only inside an open message; every message closed before the run ends.
- A tool call is ``START`` → any ``ARGS`` → ``END``, by id, ids never reused; its
  ``RESULT`` only after its ``END``; every call ended before the run ends.
- A subagent is ``SUBAGENT_STARTED`` → its events, each carrying its
  ``subagentRunId`` → ``SUBAGENT_FINISHED`` or ``SUBAGENT_ERROR``; an id is never
  reused, nothing carries an id that is not open, and every subagent is closed before
  the run ends. ``parentToolCallId``, when given, names a call already started.
"""

from __future__ import annotations

import json
from typing import Any

TERMINAL = ("RUN_FINISHED", "RUN_ERROR")


def decode(body: str) -> list[dict[str, Any]]:
    """The events of an SSE body."""
    return [json.loads(line[len("data:"):].strip())
            for chunk in body.split("\n\n") for line in chunk.splitlines()
            if line.startswith("data:")]


def verify(events: list[dict[str, Any]]) -> None:
    assert events, "an empty stream"
    assert events[0]["type"] == "RUN_STARTED", events[0]
    assert events[-1]["type"] in TERMINAL, events[-1]
    assert sum(e["type"] in TERMINAL for e in events) == 1, "one terminal event"
    open_messages: set[str] = set()
    calls = _ToolCalls()
    subagents = _Subagents()
    for event in events:
        kind = event["type"]
        subagents.see(event, calls)
        if kind.startswith("TOOL_CALL_"):
            calls.see(event)
        elif kind == "TEXT_MESSAGE_START":
            assert event["messageId"] not in open_messages
            open_messages.add(event["messageId"])
        elif kind == "TEXT_MESSAGE_CONTENT":
            assert event["messageId"] in open_messages, "content outside a message"
            assert event["delta"], "empty content"
        elif kind == "TEXT_MESSAGE_END":
            open_messages.remove(event["messageId"])
        elif kind in TERMINAL:
            assert not open_messages, "a message left open"
            assert not calls.open, "a tool call left open"
            assert not subagents.open, "a subagent left open"


class _Subagents:
    def __init__(self) -> None:
        self.open: set[str] = set()
        self.seen: set[str] = set()

    def see(self, event: dict[str, Any], calls: _ToolCalls) -> None:
        kind, run = event["type"], event.get("subagentRunId")
        if kind == "SUBAGENT_STARTED":
            assert run and run not in self.seen, "a reused subagent run id"
            parent = event.get("parentToolCallId")
            assert parent is None or parent in calls.open | calls.ended, "an unknown parent"
            self.open.add(run)
            self.seen.add(run)
        elif kind in ("SUBAGENT_FINISHED", "SUBAGENT_ERROR"):
            assert run in self.open, "closing a subagent that is not open"
            self.open.remove(run)
        elif run is not None:
            assert run in self.open, f"{kind} carries a subagent that is not open"


class _ToolCalls:
    def __init__(self) -> None:
        self.open: set[str] = set()
        self.ended: set[str] = set()

    def see(self, event: dict[str, Any]) -> None:
        kind, call = event["type"], event["toolCallId"]
        if kind == "TOOL_CALL_START":
            assert call not in self.open and call not in self.ended, "a reused call id"
            assert event["toolCallName"]
            self.open.add(call)
        elif kind == "TOOL_CALL_ARGS":
            assert call in self.open, "args outside a call"
        elif kind == "TOOL_CALL_END":
            self.open.remove(call)
            self.ended.add(call)
        elif kind == "TOOL_CALL_RESULT":
            assert call in self.ended, "a result before its call ended"


def tool_calls(events: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [e for e in events if e["type"] == f"TOOL_CALL_{kind}"]


def text_of(events: list[dict[str, Any]]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
