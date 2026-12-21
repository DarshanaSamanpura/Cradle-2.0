"""Gap topics — the kinds of "this is missing in my world" a project expects.

DERIVED FROM docs/reference/INBOX.md §4 ("Reporting a gap") and
CRADLE-DECISIONS.md #88.

An agent reports a gap with ``report_gap``; a topic is optional. A project
declares the topics it expects, at import, in a project module beside its piles:

    declare_gap("labour_list", "The standard labour list: operations, hours and rates.")

A topic does two things: its description is what the agent reads to choose it,
and every report under it goes to one open item per owner, counted, however many
of the owner's seats report it. Where a gap goes is not the topic's business: it
goes to the reporting seat's owner, like a question, and moves up the chart on
the owner's deadline (developer, 2026-10-18).
"""

from __future__ import annotations

import re

_NAME = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_TOPICS: dict[str, str] = {}


def declare_gap(topic: str, description: str) -> None:
    """Declare a gap topic agents can report under."""
    if not _NAME.match(topic):
        raise ValueError(f"gap topic {topic!r} must be lowercase letters, digits and _")
    if not description.strip():
        raise ValueError(f"gap topic {topic!r} needs a description an agent can read")
    existing = _TOPICS.get(topic)
    if existing is not None and existing != description:
        raise ValueError(f"gap topic {topic!r} is declared twice")
    _TOPICS[topic] = description.strip()


def known_topics() -> frozenset[str]:
    return frozenset(_TOPICS)


def described() -> list[dict[str, str]]:
    """Every topic with its description — for the tool and the admin listing."""
    return [{"topic": topic, "description": text} for topic, text in sorted(_TOPICS.items())]
