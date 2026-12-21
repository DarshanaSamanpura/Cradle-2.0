"""Asking up, and reading the inbox.

DERIVED FROM docs/reference/INBOX.md §1, §4 and §9.

An item is visible to the seat it is addressed to — whoever acts in it, or, for
an implicit seat, its person. What it shows of the agent's work comes from the
audit log by the refused call's correlation id, not from the agent's account;
the agent's own title and reasons are returned as text, for display only.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent import paging
from agent.authz import Principal, declarations, requires
from agent.paging import Page, PageRequest
from agent.seats.context import current_case
from agent.services.errors import Refused
from agent.services.inbox import _corrections
from agent.services.inbox._items import (
    NewItem,
    Proposal,
    add_message,
    add_proposal,
    covered_seats,
    item_for_me,
    open_item,
)
from agent.services.inbox._seats import parent_of_agent_seat
from agent.transactions import connection, transactional


@requires("inbox:ask", risk="write", entity_from_result="id", audit_fields=("id",))
@transactional
def ask_owner(principal: Principal, title: str, question: str,
              capability: str | None = None, arguments: dict[str, Any] | None = None,
              case_ref: str | None = None) -> dict[str, Any]:
    """Ask your owner something you cannot settle yourself — optionally proposing
    the exact call you would make, for them to approve as themselves.

    One open question per seat and case: asking again while it waits adds to it."""
    if principal.kind != "agent" or principal.seat_id is None:
        raise Refused("only an agent acting in its seat asks its owner")
    if not title.strip() or not question.strip():
        raise Refused("a question needs a title and the question itself")
    case_ref = case_ref or current_case()  # the case this run was woken for (#69)
    with connection().cursor() as cur:
        parent, deadline_hours = parent_of_agent_seat(cur, principal.seat_id)
        proposal = None if capability is None else Proposal(capability, arguments or {},
                                                            principal.id, question)
        item_id, new = open_item(
            cur,
            NewItem(kind="question", addressed_to=parent, title=title,
                    tenant_id=principal.tenant_id, deadline_hours=deadline_hours,
                    raised_by_seat=uuid.UUID(principal.seat_id), raised_by=principal.id,
                    case_ref=case_ref, dedupe_key=_question_key(principal.seat_id, case_ref)),
            proposal, "Raised by the agent",
        )
        if not new and proposal is not None:
            add_proposal(cur, item_id, proposal)
        add_message(cur, item_id, "agent", principal.id, question)
    if new:
        return {"id": str(item_id)}
    return {"id": str(item_id), "already_open": True, "note": ALREADY_ASKED}


#: What an agent reads when it asks again about a case its owner has not answered
#: yet (CRADLE-DECISIONS.md #85).
ALREADY_ASKED = ("You already asked your owner about this case and it is still waiting "
                 "for them; this question was added to it. Do not ask again until it is "
                 "answered.")


def _question_key(seat_id: str, case_ref: str | None) -> str | None:
    """The same seat asking about the same case reuses its open question. With no
    case there is nothing safe to merge on, so every question stands alone."""
    return None if case_ref is None else f"question:{seat_id}:{case_ref}"


_SUMMARY = (
    "SELECT i.id, i.kind, i.title, i.case_ref, i.state, i.deadline, i.created_at, "
    "  i.times_raised, i.topic, "
    "  i.raised_by_seat AS raised_by_seat_id, s.title AS raised_by_seat, "
    "  i.addressed_to AS addressed_to_id, a.title AS addressed_to, "
    "  (SELECT max(version) FROM inbox_proposals p WHERE p.item_id = i.id) AS version"
    "{keys} "
    "FROM inbox_items i LEFT JOIN positions s ON s.id = i.raised_by_seat "
    "JOIN positions a ON a.id = i.addressed_to "
    "WHERE i.addressed_to = ANY(%s) AND (%s::text IS NULL OR i.state = %s)"
)
_MOST_URGENT = (("i.deadline", "timestamptz"), ("i.id", "uuid"))


def _summary(row: Any) -> dict[str, Any]:
    return {"id": str(row["id"]), "kind": row["kind"], "title": row["title"],
            "case_ref": row["case_ref"], "state": row["state"],
            "deadline": row["deadline"].isoformat(), "created_at": row["created_at"].isoformat(),
            "raised_by_seat": row["raised_by_seat"],
            "raised_by_seat_id": None if row["raised_by_seat_id"] is None
            else str(row["raised_by_seat_id"]),
            "addressed_to": row["addressed_to"], "addressed_to_id": str(row["addressed_to_id"]),
            "version": row["version"], "times_raised": row["times_raised"], "topic": row["topic"]}


@requires("inbox:list", risk="read")
@transactional
def list_items(principal: Principal, state: str | None = "open",
               page: PageRequest | None = None) -> Page:
    """The items addressed to your seat — or to a vacant seat beneath it you are
    covering — most urgent first, a page at a time, open ones by default, or in
    every state; with how many there are in all.

    ``state=None`` lists every state. ``raised_by_seat`` is the raising seat's
    title, ``raised_by_seat_id`` its id."""
    page = page or PageRequest()
    with connection().cursor() as cur:
        seats = covered_seats(cur, principal)
        if not seats:
            return {"items": [], "next_cursor": None, "total": 0}
        rest, rest_params = paging.tail(_MOST_URGENT, page)
        cur.execute(_SUMMARY.replace("{keys}", paging.sort_keys(_MOST_URGENT)) + rest,  # nosec B608
                    (seats, state, state, *rest_params))
        rows = cur.fetchall()
        cur.execute("SELECT count(*) AS n FROM inbox_items WHERE addressed_to = ANY(%s) "
                    "AND (%s::text IS NULL OR state = %s)", (seats, state, state))
        counted = cur.fetchone()
    return {**paging.page_of(rows, page, paging.row_key, _summary),
            "total": 0 if counted is None else counted["n"]}


@requires("inbox:read", risk="read", entity="item_id")
@transactional
def get_item(principal: Principal, item_id: str) -> dict[str, Any]:
    """One item in full: its proposals, conversation, executions, and what the
    agent did — from the audit log, not from the agent's own account."""
    with connection().cursor() as cur:
        item = item_for_me(cur, principal, item_id)
        iid = item["id"]
        cur.execute("SELECT version, capability, arguments, executable, reasons, proposed_by, "
                    "created_at FROM inbox_proposals WHERE item_id = %s ORDER BY version",
                    (iid,))
        proposals = [_proposal(r) for r in cur.fetchall()]
        cur.execute("SELECT seq, author_kind, author_id, body, version_seen, created_at "
                    "FROM inbox_messages WHERE item_id = %s ORDER BY seq", (iid,))
        messages = [_row(r) for r in cur.fetchall()]
        cur.execute("SELECT version, executed_by, outcome, failure, result, executed_at "
                    "FROM inbox_executions WHERE item_id = %s ORDER BY executed_at", (iid,))
        executions = [_row(r) for r in cur.fetchall()]
        trail: list[dict[str, Any]] = []
        if item["correlation_id"] is not None:
            cur.execute("SELECT occurred_at, capability, outcome, actor_id, actor_kind, failure "
                        "FROM audit_log WHERE correlation_id = %s ORDER BY occurred_at",
                        (item["correlation_id"],))
            trail = [_row(r) for r in cur.fetchall()]
        seat_title = None
        if item["raised_by_seat"] is not None:
            cur.execute("SELECT title FROM positions WHERE id = %s", (item["raised_by_seat"],))
            seat = cur.fetchone()
            seat_title = None if seat is None else seat["title"]
        cur.execute("SELECT title FROM positions WHERE id = %s", (item["addressed_to"],))
        addressed = cur.fetchone()
        correction = _corrections.of_item(cur, iid)
    return {**_summary({**item, "raised_by_seat": seat_title,
                        "raised_by_seat_id": item["raised_by_seat"],
                        "addressed_to": None if addressed is None else addressed["title"],
                        "addressed_to_id": item["addressed_to"],
                        "version": len(proposals) or None}),
            "proposals": proposals, "messages": messages, "executions": executions,
            "correction": correction,
            "running_since": None if item["running_since"] is None
            else item["running_since"].isoformat(),
            "what_the_agent_did": trail}


def _proposal(row: Any) -> dict[str, Any]:
    """A proposal, with ``learns``: whether a correction of it would be taught —
    false for a capability declaring its corrections one-offs (#96)."""
    spec = declarations().get(row["capability"])
    return {**_row(row), "learns": spec is None or spec.learns}


def _row(row: Any) -> dict[str, Any]:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else
                str(v) if isinstance(v, uuid.UUID) else v) for k, v in row.items()}
