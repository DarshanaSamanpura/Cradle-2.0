"""An AG-UI ``RunAgentInput``, read as one Cradle turn (CRADLE-DECISIONS.md #112).

The server owns the conversation. AG-UI lets a client send the whole history; Cradle
takes only the person's new message — the last message, which must be theirs — and
ignores every earlier one, so a client cannot write the agent's past replies for it.
The agent's history is its own conversation log. Tools a client declares are ignored:
Cradle has no tools that run in the browser (a fill is a server tool, #100).

A run that answers interrupts carries ``resume`` (#113); it may carry a new message
too, or none — its last message is then whatever the client last sent, and whether
that was already answered is the route's to tell (``interrupts.prepare``).

The screen the person is on travels as one ``context`` entry described
``cradle.screen``, its value the screen description (#100), validated as before.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ag_ui.core import ResumeEntry, RunAgentInput, TextPart, UserMessage
from pydantic import ValidationError

from agent.agui.limits import MAX_CONTEXT, MAX_MESSAGE_CHARS, MAX_RESUME
from agent.chat import ChatRun
from agent.screens.description import ScreenDescription
from agent.services.errors import Invalid

#: The ``context`` entry that carries the screen description.
SCREEN_CONTEXT = "cradle.screen"
_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")


@dataclass(frozen=True)
class AguiTurn:
    """What a run asks: the person's message (None in a run that only resumes), its
    thread and run, the screen, and the answers to interrupts."""

    text: str | None
    chat_run: ChatRun
    screen: ScreenDescription | None = None
    resume: tuple[ResumeEntry, ...] = ()


def read(run: RunAgentInput) -> AguiTurn:
    """The turn ``run`` asks for; ``Invalid`` (422) when it asks for none."""
    for name, value in (("threadId", run.thread_id), ("runId", run.run_id)):
        if not _ID.fullmatch(value):
            raise Invalid(f"{name} must be 1 to 128 letters, digits or . _ : -")
    resume = tuple(run.resume or ())
    if len(resume) > MAX_RESUME:
        raise Invalid(f"a run answers at most {MAX_RESUME} interrupts")
    if len(run.context or []) > MAX_CONTEXT:
        raise Invalid(f"a run carries at most {MAX_CONTEXT} context entries")
    text, message_id = _new_message(run, required=not resume)
    return AguiTurn(text, ChatRun(run.thread_id, run.run_id, message_id), _screen(run),
                    resume)


def _new_message(run: RunAgentInput, *, required: bool) -> tuple[str | None, str | None]:
    """The person's new message and its id: the last message, theirs, and text."""
    last = run.messages[-1] if run.messages else None
    if not isinstance(last, UserMessage):
        if required:
            raise Invalid("a run needs the person's new message, last")
        return None, None
    content = last.content
    if isinstance(content, str):
        text = content
    elif all(isinstance(part, TextPart) for part in content):
        text = "\n".join(part.text for part in content if isinstance(part, TextPart))
    else:
        raise Invalid("only text messages are taken")
    if not text.strip():
        raise Invalid("the message is empty")
    if len(text) > MAX_MESSAGE_CHARS:
        raise Invalid(f"a message is at most {MAX_MESSAGE_CHARS:,} characters")
    return text, last.id


def _screen(run: RunAgentInput) -> ScreenDescription | None:
    """The screen description from ``context``, if one was sent."""
    sent = [c.value for c in run.context or [] if c.description == SCREEN_CONTEXT]
    if not sent:
        return None
    if len(sent) > 1:
        raise Invalid(f"send one {SCREEN_CONTEXT} context entry, not {len(sent)}")
    try:
        return ScreenDescription.model_validate_json(sent[0])
    except ValidationError as err:
        raise Invalid(f"the screen description is malformed: {err.errors()[0]['msg']}") \
            from err
