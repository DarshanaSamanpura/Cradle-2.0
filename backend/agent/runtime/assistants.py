"""The reference setup assistant and approval classifier — one LLM call each.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Setting up by
conversation"), docs/reference/INBOX.md §5 ("Approving by message"), AGENT.md §7
→ Models and CRADLE-DECISIONS.md #36, #46.

Neither needs memory or tools, so each is a single call to the SDK's LLM client
with one reply tool for structured output. Both stay inside their seam's
guarantees: the assistant only proposes (the service checks every proposal and
a person applies it), and the classifier sees the person's message alone and
answers ``neither`` whenever it is not sure. Multilingual by construction —
the model reads the language, nothing here matches keywords.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from agent.approval_classifier import Verdict
from agent.runtime.llm import build_llm
from agent.runtime.prompts import CLASSIFIER_PROMPT, setup_prompt
from agent.settings import Settings
from agent.setup_assistant import Reply, SetupContext, Turn

log = logging.getLogger(__name__)

_PROPOSAL_FIELDS: dict[str, Any] = {
    "kind": {"type": "string", "enum": ["delegate", "revoke", "limit", "ask_first", "subscribe",
                                        "unsubscribe", "budget", "deadline", "describe",
                                        "memory"]},
    "capabilities": {"type": "array", "items": {"type": "string"}},
    "capability": {"type": "string"}, "condition": {"type": "string"},
    "description": {"type": "string"}, "ask": {"type": "boolean"},
    "event_key": {"type": "string"}, "filter": {"type": "string"},
    "filter_description": {"type": "string"}, "pile": {"type": "string"},
    "stuck_after_hours": {"type": "integer"}, "metric": {"type": "string"},
    "period": {"type": "string"}, "cap": {"type": "number"}, "warn_at": {"type": "number"},
    "hours": {"type": "integer"},
    "remember": {"type": "string"}, "never_remember": {"type": "string"},
    "link_to": {"type": "string"}, "look_first": {"type": "string"},
    "links": {"type": "array", "items": {"type": "string"}},
    "missing": {"type": "array", "items": {"type": "string"}},
}
SETUP_TOOL: dict[str, Any] = {
    "name": "reply",
    "description": "Answer the manager. Always call this exactly once.",
    "input_schema": {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "What you say, in the manager's language."},
            "suggestions": {"type": "array", "items": {"type": "string"},
                            "description": "Up to four short replies the manager might send next."},
            "proposal": {"type": "object", "properties": _PROPOSAL_FIELDS, "required": ["kind"],
                         "description": "At most one change to offer. Omit when none fits."},
        },
        "required": ["text"],
    },
}
VERDICT_TOOL: dict[str, Any] = {
    "name": "verdict",
    "description": "Record what the message decides. Always call this exactly once.",
    "input_schema": {"type": "object", "required": ["verdict"], "properties": {
        "verdict": {"type": "string", "enum": ["approve", "reject", "neither"]}}},
}
_FALLBACK = "Something went wrong on my side. Could you say that again?"


def _tool_input(response: Any, name: str) -> dict[str, Any] | None:
    for call in getattr(response, "tool_calls", None) or []:
        if call.name == name and isinstance(call.input, dict):
            return call.input
    return None


class LlmSetupAssistant:
    """``(SetupContext, turns) -> Reply`` on ``SETUP_ASSISTANT_MODEL``."""

    def __init__(self, settings: Settings) -> None:
        self._llm = build_llm(settings, settings.setup_assistant_model)

    def __call__(self, context: SetupContext, turns: Sequence[Turn]) -> Reply:
        messages = [{"role": "user" if t.speaker == "person" else "assistant", "content": t.text}
                    for t in turns if t.text.strip()]
        if not messages or messages[0]["role"] != "user":
            messages.insert(0, {"role": "user", "content": "Help me set up this agent seat."})
        model = self._llm.select_model(messages[-1]["content"])
        response = self._llm.chat(setup_prompt(context), messages, [SETUP_TOOL], model=model)
        answer = _tool_input(response, "reply")
        if answer is None:
            return Reply(text=(response.text or _FALLBACK).strip())
        proposal = answer.get("proposal")
        suggestions = answer.get("suggestions") or []
        return Reply(
            text=str(answer.get("text") or _FALLBACK),
            suggestions=tuple(s for s in suggestions if isinstance(s, str))[:4],
            proposal=proposal if isinstance(proposal, dict) and proposal.get("kind") else None,
        )


class LlmApprovalClassifier:
    """``text -> approve | reject | neither`` on ``APPROVAL_CLASSIFIER_MODEL``."""

    def __init__(self, settings: Settings) -> None:
        self._llm = build_llm(settings, settings.approval_classifier_model)

    def __call__(self, text: str) -> Verdict:
        model = self._llm.select_model(text)
        response = self._llm.chat(CLASSIFIER_PROMPT, [{"role": "user", "content": text}],
                                  [VERDICT_TOOL], model=model)
        answer = _tool_input(response, "verdict") or {}
        verdict = answer.get("verdict")
        if verdict in ("approve", "reject", "neither"):
            return verdict  # type: ignore[no-any-return]
        log.warning("approval classifier gave no verdict — treating the message as neither")
        return "neither"
