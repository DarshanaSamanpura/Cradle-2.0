"""The setup assistant — a manager sets up and changes an agent seat by talking.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Setting up by conversation")
and CRADLE-DECISIONS.md #36.

**It proposes; it never changes anything.** Given the seat's context and the
conversation so far, the assistant answers with text, optional suggested replies
and at most one proposed change. The service checks every proposal against what
the seat could actually be given (``services/agent_seats/_proposals.py``) and
drops one that fails; the person then applies it through the same endpoints the
seat page uses, as themselves. So the assistant adds no authority path: a model
that misreads, or is talked into something, can only produce a card a person
declines, or one the server refuses.

**It is an LLM.** Understanding "chase suppliers who haven't sent an order
number" — in any language — is a model's job; Cradle's multilingual rule rejects
keyword matching. With an LLM key configured, startup installs the reference
(``agent/runtime/assistants.py``); without one the endpoint says so (409,
``code: "assistant_not_installed"``) and managers use the seat page. A project
installs its own at import, and the reference never replaces it:

    from agent import setup_assistant
    setup_assistant.install(my_assistant)   # (SetupContext, turns) -> Reply

A failing assistant yields a plain message, never a proposal.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

log = logging.getLogger(__name__)

#: The kinds of change a proposal may be — one per existing agent-seat capability.
PROPOSAL_KINDS = ("delegate", "revoke", "limit", "ask_first", "subscribe", "unsubscribe",
                  "budget", "deadline", "describe", "memory")


@dataclass(frozen=True)
class Turn:
    """One message of the conversation, as the client sends it back each time."""

    speaker: Literal["person", "assistant"]
    text: str


@dataclass(frozen=True)
class SetupContext:
    """What the assistant may know about the seat — and the only things it may
    propose from: ``delegable`` capabilities, ``subscribable`` events, ``piles``."""

    seat_id: str
    title: str
    reports_to: str
    delegated: Mapping[str, Mapping[str, Any]]
    subscriptions: Sequence[Mapping[str, Any]]
    budgets: Sequence[Mapping[str, Any]]
    deadline_hours: int
    delegable: Sequence[str]
    subscribable: Sequence[str]
    piles: Sequence[Mapping[str, Any]]
    capabilities: Mapping[str, Mapping[str, Any]]
    #: The seat's job as it stands — what a ``describe`` proposal would replace.
    description: str = ""
    #: Its memory instructions as they stand — the four parts, or None when none are
    #: agreed — what a ``memory`` proposal would replace (CRADLE-DECISIONS.md #106).
    memory: Mapping[str, str] | None = None
    #: The kinds of thing it can link what it remembers to: the project's anchors,
    #: ``{"kind", "trigger"}``. A ``memory`` proposal links to these only.
    anchors: Sequence[Mapping[str, str]] = ()
    #: What it is waiting on now, as its own prompt says it, and the gap topics it
    #: may report — what to draft memory instructions from.
    open_loops: str = ""
    gap_topics: Sequence[Mapping[str, str]] = ()
    #: Proposals the person accepted in this conversation and will apply at the final
    #: confirmation — not on the seat yet, so not in the fields above. Treat them as
    #: done; never propose one again (CRADLE-DECISIONS.md #70). Sent by the client, so
    #: they inform the assistant and grant nothing.
    pending: Sequence[Mapping[str, Any]] = ()


@dataclass(frozen=True)
class Reply:
    """The assistant's answer. ``proposal`` is ``{"kind": ..., ...}`` — see
    ``PROPOSAL_KINDS`` and ``_proposals.py`` for each kind's fields."""

    text: str
    suggestions: Sequence[str] = field(default_factory=tuple)
    proposal: Mapping[str, Any] | None = None


Assistant = Callable[[SetupContext, Sequence[Turn]], Reply]

_installed: Assistant | None = None


def install(assistant: Assistant | None) -> None:
    """Install the project's assistant — or ``None`` to turn conversational setup off."""
    global _installed
    _installed = assistant


def installed() -> bool:
    return _installed is not None


def ask(context: SetupContext, turns: Sequence[Turn]) -> Reply:
    """The installed assistant's reply. A failure or a malformed answer is a
    plain message with no proposal. Call only when ``installed()``."""
    assert _installed is not None  # nosec B101 — callers check installed() first
    try:
        reply = _installed(context, turns)
    except Exception:  # noqa: BLE001 — a failing assistant proposes nothing
        log.exception("setup assistant failed")
        return Reply("Something went wrong on my side. Could you say that again?")
    if not isinstance(reply, Reply):
        log.error("setup assistant returned %r, not a Reply", type(reply).__name__)
        return Reply("Something went wrong on my side. Could you say that again?")
    return reply
