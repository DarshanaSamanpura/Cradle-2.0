"""An agent seat's memory instructions: what it remembers, and how.

DERIVED FROM CRADLE-DECISIONS.md #106 (Garage Desk's agent-memory record, decided
with the developer on 2026-10-20). Each agent seat carries its own instructions
beside its job, in four parts under fixed headings — **Remember**, **Never
remember**, **Link it to**, **Look first**. They are stored as the four parts
(``positions.memory``), never as one text, so an edit can never lose or rename a
heading; the seat's prompt and its Briefing render them the same way.

None stored means none agreed yet: the seat is then told to remember only what
its job plainly needs and to ask its manager. They add to the fixed text every
agent gets (``role.py``'s deduplication and anchoring) and never replace it.

``describe_memory`` is a system read for the seat runtime and the Briefing, like
``lessons.py`` — not a capability. The capability that sets them is
``set_agent_memory``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from agent.transactions import connection, transactional

#: The four parts, in order, with the heading each is rendered under.
PARTS: tuple[tuple[str, str], ...] = (
    ("remember", "Remember"),
    ("never_remember", "Never remember"),
    ("link_to", "Link it to"),
    ("look_first", "Look first"),
)
PART_MAX = 2000

NONE_AGREED = ("No memory instructions are agreed for you yet. Remember only what your "
               "job plainly needs, and ask your manager what you should keep and what "
               "you should never keep.")


def cleaned(memory: Mapping[str, Any] | None) -> dict[str, str] | None:
    """The four parts as stored: known parts only, each trimmed text of at most
    ``PART_MAX`` characters, every part present. None when all are empty — that
    clears them. Raises ``ValueError`` in words a manager can act on."""
    if memory is None:
        return None
    known = {key for key, _ in PARTS}
    unknown = sorted(set(memory) - known)
    if unknown:
        raise ValueError(f"memory instructions have four parts: {', '.join(sorted(known))}"
                         f" — not {', '.join(unknown)}")
    parts: dict[str, str] = {}
    for key, heading in PARTS:
        text = memory.get(key)
        if text is None:
            text = ""
        if not isinstance(text, str):
            raise ValueError(f"'{heading}' is text")
        text = text.strip()
        if len(text) > PART_MAX:
            raise ValueError(f"'{heading}' is at most {PART_MAX} characters")
        parts[key] = text
    return parts if any(parts.values()) else None


def rendered(memory: Mapping[str, Any] | None) -> str:
    """The instructions as the seat's prompt and its Briefing show them: each part
    under its heading, an empty part said to be empty — or ``NONE_AGREED``."""
    if not memory or not any(str(memory.get(key) or "").strip() for key, _ in PARTS):
        return NONE_AGREED
    blocks = []
    for key, heading in PARTS:
        text = str(memory.get(key) or "").strip()
        blocks.append(f"**{heading}**\n{text or 'Nothing agreed for this part.'}")
    return "\n\n".join(blocks)


@transactional
def describe_memory(seat_id: str) -> str:
    """The seat's memory instructions as they stand now, rendered — read on every
    turn, so an edit reaches the next one."""
    with connection().cursor() as cur:
        cur.execute("SELECT memory FROM positions WHERE id = %s", (uuid.UUID(seat_id),))
        row = cur.fetchone()
    return rendered(None if row is None else row["memory"])
