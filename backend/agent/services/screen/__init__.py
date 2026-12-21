"""The Assistant panel — a person and their company's Screen Assistant.

DERIVED FROM CRADLE-DECISIONS.md #99 (screen awareness). ``org_screen_assistant:ask``
lets a person talk to their own company's Screen Assistant, and to no other seat — and
take back what it filled for them (``agent/screens/undo.py``, #104).
"""

from __future__ import annotations

from agent.services.screen.ask import NO_ACCESS, screen_target

ASK = "org_screen_assistant:ask"

__all__ = ["ASK", "NO_ACCESS", "screen_target"]
