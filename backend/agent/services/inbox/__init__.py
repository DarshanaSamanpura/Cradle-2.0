"""The inbox — what agents could not settle alone, for people to decide.

DERIVED FROM docs/reference/INBOX.md and CRADLE-DECISIONS.md #22, #23, #31.

Items are raised three ways: by the gate when it stops an agent
(``_refusals.raise_refusal``, reached only through the tool adapter, so the
kinds that say "the gate stopped this" cannot be forged), by an agent asking its
owner (``ask_owner``, which every agent holds), and — in later commits — by
deadlines, vacancies and budgets. People list, read and decide them.
"""

from __future__ import annotations

from agent.services.inbox.decide import decide_item
from agent.services.inbox.items import ask_owner, get_item, list_items
from agent.services.inbox.messages import follow, post_message, reply

__all__ = ["ask_owner", "decide_item", "follow", "get_item", "list_items", "post_message",
           "reply"]
