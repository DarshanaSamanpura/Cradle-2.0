"""Chat handler — the per-message agent loop.

A ``ChatHandler`` takes a user message + user_id and yields response chunks.
With a ``ChatTarget`` the person is talking to one of their agent seats: the
agent answers from its own fabric and acts only as itself, through its
delegations, limits and risk gate (docs/reference/VIRTUAL-EMPLOYEES.md §6,
CRADLE-DECISIONS.md #13, #45). Without one, the person talks to their own memory.

``make_handler`` returns Cradle's reference handler (``agent/runtime/``) once
an LLM provider key is configured, and ``EchoHandler`` before that — so a fresh
agent runs end to end on day one with no key at all. A project replaces the
reference by returning its own handler here. The AG-UI routes in
``agent/routes/agui_routes.py`` don't care which handler they get.

DERIVED FROM AGENT.md §8 (Interfaces — chat protocol), §7 → Models and §5.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from agent.settings import Settings

if TYPE_CHECKING:
    from agent.screens.description import ScreenDescription

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatTarget:
    """The agent seat a person is talking to, resolved by ``chat_target``.
    ``adapter`` builds the agent's principal fresh on every turn."""

    seat_id: str
    agent_id: str
    title: str
    job: str
    fabric: str
    adapter: Any
    #: The screen the person is on, when the message comes from the Assistant panel:
    #: the target is then the company's Screen Assistant (CRADLE-DECISIONS.md #99, #100).
    screen: ScreenDescription | None = None
    #: The declared form open on that screen, when the person may open it — checked
    #: by ``screen_target``; None makes the turn help only (CRADLE-DECISIONS.md #101).
    form_id: str | None = None
    #: The person asking, resolved: the Screen Assistant acts for them, never with
    #: more than they may see (``Principal.for_person``, CRADLE-DECISIONS.md #104).
    requester: Any = None
    #: The person's own buddy (CRADLE-DECISIONS.md #114): it acts for ``requester``,
    #: in the seat they act in now, less what is withheld (``buddies.for_person``).
    buddy: bool = False
    #: On a buddy's turn sent from a screen: the company's Screen Assistant, resolved
    #: for the person with that screen — whom ``ask_screen_assistant`` consults (#115).
    #: None when the turn has no screen or the person may not ask it.
    consult: ChatTarget | None = None


@dataclass(frozen=True)
class StreamEvent:
    """Something other than text for the chat stream, sent as an SSE event of its own
    type beside the text chunks — a ``fill`` for the screen (CRADLE-DECISIONS.md #100)."""

    type: str
    body: dict[str, Any]


#: The ``StreamEvent`` types the reference handler streams beside its text: a tool
#: began and ended — by name only, never its arguments or result (#112) — the Screen
#: Assistant filled the open form (#100), and the turn raised inbox items (#113).
TOOL_STARTED = "tool_started"
TOOL_ENDED = "tool_ended"
FILL = "fill"
#: The inbox items a chat turn raised — approvals it was refused into, questions it
#: asked — sent once, at the end of the turn (#113).
RAISED = "raised"
#: A buddy consulting the Screen Assistant (CRADLE-DECISIONS.md #115): the consult
#: began, one thing the Screen Assistant streamed (``chunk``: text or a StreamEvent),
#: and it ended — answered or failed. Each carries the consult's ``subagent_run_id``.
CONSULT_STARTED = "consult_started"
CONSULT_CHUNK = "consult_chunk"
CONSULT_FINISHED = "consult_finished"
CONSULT_FAILED = "consult_failed"


class Refusal(str):
    """What the agent says when a turn cannot go on — stopped, out of budget, timed
    out, unavailable. Plain text to whatever reads the stream as text (a seat run's
    reply); the AG-UI stream ends the run with it as a ``RunError`` carrying ``code``
    (CRADLE-DECISIONS.md #112)."""

    code: str

    def __new__(cls, message: str, code: str) -> Refusal:
        said = super().__new__(cls, message)
        said.code = code
        return said


@dataclass(frozen=True)
class ChatRun:
    """The AG-UI thread and run a turn belongs to (CRADLE-DECISIONS.md #112). The
    thread is the conversation the agent's short-term memory continues; the handler
    scopes it to the person and the agent, so nobody continues another's thread."""

    thread_id: str
    run_id: str
    #: The id of the person's message this run answers; None when it answers none
    #: (a run that only resumes, #113).
    message_id: str | None = None


# ── Handler interface ───────────────────────────────────────────────


@runtime_checkable
class ChatHandler(Protocol):
    """A chat handler streams response chunks for a single user turn."""

    name: str

    def respond(self, text: str, user_id: str | None, target: ChatTarget | None = None,
                chat_run: ChatRun | None = None,
                ) -> AsyncIterator[str | StreamEvent]:
        """Yield text chunks, and any ``StreamEvent`` for the screen; a ``Refusal`` when
        the turn cannot go on. ``chat_run`` is the AG-UI thread and run (None: one
        ongoing conversation per person and agent).
        Implementations are async generators."""
        ...


# ── EchoHandler — works without LLM or SDK ──────────────────────────


class EchoHandler:
    """Fallback handler. Echoes the user's message back in chunks.

    Useful as the day-zero default so a fresh Cradle agent has a working
    chat surface before the developer configures an LLM key.
    """

    name = "echo"

    async def respond(self, text: str, user_id: str | None, target: ChatTarget | None = None,
                      chat_run: ChatRun | None = None) -> AsyncIterator[str]:
        marker = f"[{user_id or 'anon'}{' → ' + target.title if target else ''}]"
        yield f"{marker} You said: "
        yield text


# ── Factory ─────────────────────────────────────────────────────────


def make_handler(settings: Settings) -> ChatHandler:
    """The reference SDK handler when an LLM key is configured, else ``EchoHandler``."""
    if not settings.has_llm_config:
        return EchoHandler()
    try:
        return _make_sdk_handler(settings)
    except ImportError:
        log.warning("hippodb-agent-sdk is not importable — chat falls back to echo; "
                    "run `make install`")
        return EchoHandler()


def _make_sdk_handler(settings: Settings) -> ChatHandler:
    """Cradle's reference handler — see ``agent/runtime/chat_handler.py`` and
    docs/reference/AGENT-RUNTIME.md for what it does and how to replace it."""
    from agent.runtime.chat_handler import SdkChatHandler

    return SdkChatHandler(settings)
