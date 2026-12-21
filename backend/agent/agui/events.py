"""A chat handler's stream, as AG-UI events (CRADLE-DECISIONS.md #112).

One turn is one AG-UI run, in the protocol's order: ``RunStarted`` first; the reply
as a text message (``TextMessageStart`` → ``TextMessageContent`` → ``TextMessageEnd``);
``RunFinished`` last — or ``RunError`` when the turn could not go on (a ``Refusal``:
stopped, out of budget, timed out, unavailable) or failed.

A tool the agent uses is an AG-UI tool call — ``ToolCallStart`` (its status line in
``metadata``), ``ToolCallEnd``, ``ToolCallResult`` "done" or "failed" — with no
arguments and no result: the screen shows activity, the audit log keeps the record.
The one tool call with arguments is ``fill_form``: the fill the server checked and
recorded (#100), sent whole when it is made, under its ``fill_id``, for the screen to
apply. Any other ``StreamEvent`` goes out as a ``Custom`` event ``cradle.<type>``.

A buddy consulting the Screen Assistant (#115) is a call of ``ask_screen_assistant``
that spawns a subagent: ``ToolCallStart`` / ``ToolCallEnd``, ``SubagentStarted`` naming
the call as ``parentToolCallId``, then everything the Screen Assistant streams — text,
tools, a fill — carrying its ``subagentRunId``, then ``SubagentFinished`` (or
``SubagentError``) and the call's ``ToolCallResult``. The SDK's own start and end of
that call are dropped: the consult is the whole call, as a fill is.

A turn that raised inbox items the person may decide ends with ``RunFinished``
``outcome: interrupt`` — one interrupt per item (``agui/interrupts.py``, #113).
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

from ag_ui.core import (
    BaseEvent,
    CustomEvent,
    Interrupt,
    RunErrorEvent,
    RunFinishedEvent,
    RunFinishedInterruptOutcome,
    RunStartedEvent,
    SubagentErrorEvent,
    SubagentFinishedEvent,
    SubagentStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)

from agent.agui.activity import CONSULT_TOOL, FILL_TOOL, label
from agent.chat import (
    CONSULT_CHUNK,
    CONSULT_FAILED,
    CONSULT_FINISHED,
    CONSULT_STARTED,
    FILL,
    RAISED,
    TOOL_ENDED,
    TOOL_STARTED,
    ChatRun,
    Refusal,
    StreamEvent,
)

log = logging.getLogger(__name__)

#: What the person reads when a turn fails for a reason nobody planned for.
FAILED = "Something went wrong with that message. Please try again."
#: A fill's tool result, as the model is told it (#100).
SENT_TO_SCREEN = "sent to the screen"

#: The interrupts for the items a turn raised — those the person may decide.
WaitingOn = Callable[[list[str]], Awaitable[list[Interrupt]]]


class RunEvents:
    """The events of one run, built in order; at most one text message is open."""

    def __init__(self, chat_run: ChatRun) -> None:
        self._chat_run = chat_run
        self._message: str | None = None
        #: Tool calls started and not yet ended, oldest first: (id, name).
        self._tools: list[tuple[str, str]] = []
        #: The inbox items the turn raised (#113).
        self.raised: list[str] = []
        #: Consults going on: subagent run id → (its tool call, the events it streams).
        self._consults: dict[str, tuple[str, RunEvents]] = {}

    def started(self) -> list[BaseEvent]:
        return [RunStartedEvent(thread_id=self._chat_run.thread_id,
                                run_id=self._chat_run.run_id)]

    def text(self, chunk: str) -> list[BaseEvent]:
        if not chunk:
            return []
        opened: list[BaseEvent] = []
        if self._message is None:
            self._message = str(uuid.uuid4())
            opened.append(TextMessageStartEvent(message_id=self._message, role="assistant"))
        return [*opened, TextMessageContentEvent(message_id=self._message, delta=chunk)]

    def event(self, event: StreamEvent) -> list[BaseEvent]:
        if event.type == TOOL_STARTED:
            return self._tool_started(str(event.body["name"]))
        if event.type == TOOL_ENDED:
            return self._tool_ended(str(event.body["name"]), bool(event.body.get("ok")))
        if event.type == FILL:
            return self._fill(event.body)
        if event.type == RAISED:
            self.raised.extend(str(item) for item in event.body["items"])
            return []
        if event.type in _CONSULT:
            return self._consult(event)
        return [CustomEvent(name=f"cradle.{event.type}", value=event.body)]

    def _consult(self, event: StreamEvent) -> list[BaseEvent]:
        run = str(event.body["subagent_run_id"])
        if event.type == CONSULT_STARTED:
            call = str(uuid.uuid4())
            self._consults[run] = (call, RunEvents(self._chat_run))
            return [*self._end_text(),
                    ToolCallStartEvent(tool_call_id=call, tool_call_name=CONSULT_TOOL,
                                       metadata={"status": label(CONSULT_TOOL)}),
                    ToolCallEndEvent(tool_call_id=call),
                    SubagentStartedEvent(subagent_run_id=run, name=str(event.body["name"]),
                                         parent_tool_call_id=call)]
        if run not in self._consults:
            return []
        call, child = self._consults[run]
        if event.type == CONSULT_CHUNK:
            chunk = event.body["chunk"]
            made = child.text(chunk) if isinstance(chunk, str) else child.event(chunk)
            return _tagged(made, run)
        del self._consults[run]
        if event.type == CONSULT_FINISHED:
            return [*_tagged(child._close(), run), SubagentFinishedEvent(subagent_run_id=run),
                    _result(call, "done")]
        return [*_tagged(child._close(), run),
                SubagentErrorEvent(subagent_run_id=run, message=str(event.body["message"]),
                                   code=str(event.body["code"])),
                _result(call, "failed")]

    def _tool_started(self, name: str) -> list[BaseEvent]:
        if name in (FILL_TOOL, CONSULT_TOOL):
            return []  # the fill, or the consult, is the whole call
        call = str(uuid.uuid4())
        self._tools.append((call, name))
        return [*self._end_text(), ToolCallStartEvent(
            tool_call_id=call, tool_call_name=name, metadata={"status": label(name)})]

    def _tool_ended(self, name: str, ok: bool) -> list[BaseEvent]:
        for open_call in reversed(self._tools):
            if open_call[1] == name:
                self._tools.remove(open_call)
                return [ToolCallEndEvent(tool_call_id=open_call[0]),
                        _result(open_call[0], "done" if ok else "failed")]
        return []

    def _fill(self, fill: dict[str, object]) -> list[BaseEvent]:
        call = str(fill["fill_id"])
        args = {"fill_id": call, "form_id": fill["form_id"], "fields": fill["fields"]}
        return [*self._end_text(),
                ToolCallStartEvent(tool_call_id=call, tool_call_name=FILL_TOOL,
                                   metadata={"status": label(FILL_TOOL)}),
                ToolCallArgsEvent(tool_call_id=call, delta=json.dumps(args)),
                ToolCallEndEvent(tool_call_id=call), _result(call, SENT_TO_SCREEN)]

    def finished(self, interrupts: list[Interrupt] | None = None) -> list[BaseEvent]:
        outcome = RunFinishedInterruptOutcome(interrupts=interrupts) if interrupts else None
        return [*self._close(), RunFinishedEvent(thread_id=self._chat_run.thread_id,
                                                 run_id=self._chat_run.run_id,
                                                 outcome=outcome)]

    def failed(self, message: str, code: str) -> list[BaseEvent]:
        return [*self._close(), RunErrorEvent(message=message, code=code)]

    def _close(self) -> list[BaseEvent]:
        """End whatever is open — a run ends with nothing open."""
        ended: list[BaseEvent] = [ToolCallEndEvent(tool_call_id=call) for call, _ in self._tools]
        self._tools.clear()
        for run, (_call, child) in list(self._consults.items()):
            ended += [*_tagged(child._close(), run), SubagentErrorEvent(
                subagent_run_id=run, message="The run ended before it answered.",
                code="interrupted")]
        self._consults.clear()
        return [*self._end_text(), *ended]

    def _end_text(self) -> list[BaseEvent]:
        if self._message is None:
            return []
        ended = TextMessageEndEvent(message_id=self._message)
        self._message = None
        return [ended]


_CONSULT = (CONSULT_STARTED, CONSULT_CHUNK, CONSULT_FINISHED, CONSULT_FAILED)


def _tagged(events: list[BaseEvent], run: str) -> list[BaseEvent]:
    """``events`` as the subagent ``run`` produced them: each carries its run id."""
    return [e.model_copy(update={"subagent_run_id": run})
            if "subagent_run_id" in type(e).model_fields else e for e in events]


def _result(call: str, content: str) -> ToolCallResultEvent:
    return ToolCallResultEvent(message_id=str(uuid.uuid4()), tool_call_id=call,
                               content=content, role="tool")


async def run_events(stream: AsyncIterator[str | StreamEvent], chat_run: ChatRun,
                     waiting_on: WaitingOn | None = None) -> AsyncIterator[BaseEvent]:
    """``stream``'s turn as one AG-UI run; with ``waiting_on``, one that raised items
    the person may decide ends waiting on them."""
    run = RunEvents(chat_run)
    for started in run.started():
        yield started
    try:
        async for chunk in stream:
            if isinstance(chunk, Refusal):
                for ended in run.failed(str(chunk), chunk.code):
                    yield ended
                return
            for event in run.text(chunk) if isinstance(chunk, str) else run.event(chunk):
                yield event
    except Exception:
        log.exception("chat run %s failed", chat_run.run_id)
        for ended in run.failed(FAILED, "failed"):
            yield ended
        return
    interrupts = await waiting_on(run.raised) if waiting_on and run.raised else None
    for ended in run.finished(interrupts):
        yield ended
