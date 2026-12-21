"""The approval classifier — does a person's message approve, reject, or neither?

DERIVED FROM docs/reference/INBOX.md §5 ("Approving by message") and
CRADLE-DECISIONS.md #23, #31.

**It sees one thing: the person's own message.** Its signature takes the text and
nothing else — not the proposal, not the agent's reasons, not the conversation —
so nothing an agent wrote can argue it into reading approval into a question.
It is only ever called on a message posted through a person's authenticated
session (``services/inbox/messages.post_message``); agents' replies, documents and tool results
never reach it.

**It is an LLM.** Cradle's multilingual rule rejects keyword matching for text
analysis — "ok", "go ahead", "ඔව්" and "oui, payez" all mean yes. With an LLM key
configured, startup installs the reference (``agent/runtime/assistants.py``);
without one, message approval is off and items are decided with the buttons. A
project installs its own at import, and the reference never replaces it:

    from agent import approval_classifier
    approval_classifier.install(my_llm_classifier)  # text -> approve | reject | neither

A classifier that cannot decide answers ``"neither"``, and ``"neither"`` never
does anything.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Literal

log = logging.getLogger(__name__)

Verdict = Literal["approve", "reject", "neither"]
Classifier = Callable[[str], Verdict]

_installed: Classifier | None = None


def install(classifier: Classifier | None) -> None:
    """Install the project's classifier — or ``None`` to turn message approval off."""
    global _installed
    _installed = classifier


def installed() -> bool:
    return _installed is not None


def classify(text: str) -> Verdict | None:
    """The verdict on ``text``, or None when no classifier is installed. Anything
    a classifier returns other than the three verdicts — or an exception — is
    ``"neither"``: an approval must be unmistakable."""
    if _installed is None:
        return None
    try:
        verdict = _installed(text)
    except Exception:  # noqa: BLE001 — a failing classifier approves nothing
        log.exception("approval classifier failed — treating the message as neither")
        return "neither"
    return verdict if verdict in ("approve", "reject", "neither") else "neither"
