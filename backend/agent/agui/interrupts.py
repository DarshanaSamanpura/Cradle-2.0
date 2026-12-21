"""Approvals and questions answered in the chat, as AG-UI interrupts
(CRADLE-DECISIONS.md #113).

When a chat turn with an agent seat raises inbox items — a call the gate sent for
approval, a question the agent asked — those addressed to the person chatting end
the run as interrupts: ``RunFinished`` with ``outcome: interrupt``. Each is the
inbox item itself: its id, its sentence, its deadline (``expiresAt``, when it moves
up the chart). The inbox stays the source of truth; nothing here is a second store.

The thread's next run answers them in ``resume``, every one (AG-UI's rule):
``resolved`` decides the item as the person — ``decide_item`` for a proposal,
``post_message`` for a question — with the same capabilities and audit as the
inbox; ``cancelled`` is "not now", and the item waits in the inbox. An item decided
meanwhile, or answered before, is reported as it stands, never decided twice. The
agent is told what was decided, then reads the person's new message, if any.

Items addressed to someone else are not interrupts: the agent says where it waits.
"""

from __future__ import annotations

import json
from typing import Any

from ag_ui.core import Interrupt, ResumeEntry

from agent.agui.limits import MAX_ARGUMENTS_BYTES, MAX_INTERRUPTS
from agent.agui.run_input import AguiTurn
from agent.authz import NotPermitted, Principal
from agent.seats import runs
from agent.services import inbox
from agent.services.errors import Conflict, Invalid, NotFound

#: What the person answers to an approval: the inbox's own choices.
APPROVAL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "decision": {"enum": ["approve", "correct", "reject"]},
        "version": {"type": "integer"},
        "arguments": {"type": "object"},
        "note": {"type": "string"},
    },
    "required": ["decision", "version"],
}
#: What the person answers to a question.
ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"answer": {"type": "string", "minLength": 1}},
    "required": ["answer"],
}
#: What opens the agent's turn after the person answered in the chat.
ANSWERED = "In this chat, your owner answered what you were waiting for:"


def waiting_on(person: Principal, item_ids: list[str]) -> list[Interrupt]:
    """The open items among ``item_ids`` the person may decide, as interrupts — at
    most ``MAX_INTERRUPTS``; the rest wait in the inbox."""
    return [_interrupt(item) for item in _open_items(person, item_ids[:MAX_INTERRUPTS])]


def beyond_cap(item_ids: list[str]) -> int:
    """How many items a run raised past what it shows as interrupts."""
    return max(0, len(item_ids) - MAX_INTERRUPTS)


def prepare(person: Principal, thread: runs.ChatThread, turn: AguiTurn) -> str:
    """What the agent reads this run: what the person decided, then their new
    message. ``Invalid`` when the run leaves an interrupt unanswered, answers one
    this thread never raised, or asks nothing."""
    raised = runs.raised_last(thread)
    waiting = {item["id"] for item in _open_items(person, raised[:MAX_INTERRUPTS])}
    given = {entry.interrupt_id: entry for entry in turn.resume}
    if waiting - given.keys():
        raise Invalid("answer every open interrupt on this thread first: "
                      + ", ".join(sorted(waiting - given.keys())))
    if given.keys() - runs.raised_ever(thread):
        raise Invalid("not an interrupt of this thread: "
                      + ", ".join(sorted(given.keys() - runs.raised_ever(thread))))
    for entry in turn.resume:
        _check_payload(entry)
    told = [_answer(person, entry, entry.interrupt_id in waiting) for entry in turn.resume]
    if told and beyond_cap(raised):
        told.append(f"- {beyond_cap(raised)} more you raised wait in their inbox.")
    text = turn.text
    if turn.resume and text is not None and turn.chat_run.message_id == runs.answered_message(
            thread):
        text = None  # the client sent its last message again; it was answered
    answered = "\n".join([ANSWERED, *told]) if told else ""
    if not answered and not text:
        raise Invalid("a run needs the person's new message or answers")
    return "\n\n".join(part for part in (answered, text) if part)


def _open_items(person: Principal, item_ids: list[str]) -> list[dict[str, Any]]:
    """The items among ``item_ids`` still open and addressed to the person."""
    found = (_readable(person, item_id) for item_id in item_ids)
    return [item for item in found if item is not None and item["state"] == "open"]


def _readable(person: Principal, item_id: str) -> dict[str, Any] | None:
    try:
        return inbox.get_item(person, item_id)
    except (NotFound, NotPermitted, Conflict):
        return None  # someone else's, or moved up the chart: not this chat's to answer


def _interrupt(item: dict[str, Any]) -> Interrupt:
    proposal = item["proposals"][-1] if item["proposals"] else None
    if proposal is None:
        asked = [m["body"] for m in item["messages"] if m["author_kind"] == "agent"]
        return Interrupt(id=item["id"], reason="input_required",
                         message="\n\n".join([item["title"], *asked[-1:]]),
                         response_schema=ANSWER_SCHEMA, expires_at=item["deadline"],
                         metadata={"kind": item["kind"]})
    shown = len(json.dumps(proposal["arguments"], default=str)) <= MAX_ARGUMENTS_BYTES
    return Interrupt(id=item["id"], reason="confirmation", message=item["title"],
                     response_schema=APPROVAL_SCHEMA, expires_at=item["deadline"],
                     metadata={"kind": item["kind"], "version": proposal["version"],
                               "capability": proposal["capability"],
                               "arguments": proposal["arguments"] if shown else None,
                               "too_large": not shown,
                               "reasons": proposal["reasons"]})


def _check_payload(entry: ResumeEntry) -> None:
    """A resolved answer carries what its schema asks — checked before any is applied."""
    if entry.status != "resolved":
        return
    payload = entry.payload
    if not isinstance(payload, dict):
        raise Invalid(f"the answer to {entry.interrupt_id} needs a payload")
    if "answer" in payload:
        if not isinstance(payload["answer"], str) or not payload["answer"].strip():
            raise Invalid(f"the answer to {entry.interrupt_id} is empty")
        return
    if payload.get("decision") not in ("approve", "correct", "reject") \
            or not isinstance(payload.get("version"), int):
        raise Invalid(f"the answer to {entry.interrupt_id} needs a decision and the "
                      "version it decides")


def _answer(person: Principal, entry: ResumeEntry, still_open: bool) -> str:
    """Apply one answer as the person; what the agent is told of it."""
    item = _readable(person, entry.interrupt_id)
    title = f'"{item["title"]}"' if item is not None else "an item you raised"
    if item is None or not still_open:
        state = "no longer theirs to decide" if item is None else f"already {item['state']}"
        return f"- {title}: {state} in the inbox."
    if entry.status == "cancelled":
        return f"- {title}: not decided yet — it waits in their inbox."
    payload: dict[str, Any] = entry.payload or {}  # checked by _check_payload
    if "answer" in payload:
        inbox.post_message(person, entry.interrupt_id, payload["answer"])
        return f'- {title}: they answered: "{payload["answer"].strip()}"'
    return f"- {title}: {_decided(person, entry.interrupt_id, payload)}"


def _decided(person: Principal, item_id: str, payload: dict[str, Any]) -> str:
    done = inbox.decide_item(person, item_id, payload["decision"], version=payload["version"],
                             arguments=payload.get("arguments"), note=payload.get("note"))
    if done.get("state") == "rejected":
        return "rejected" + (f' — "{payload["note"]}"' if payload.get("note") else "") + "."
    if done.get("state") == "approved":
        return "approved, and it ran."
    if done.get("failure"):
        return f"approved, but it failed: {done['failure']}. It stays open in their inbox."
    return f"approved; it is now {done.get('state', 'with the seat above')}."
