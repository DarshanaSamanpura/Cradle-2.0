"""Custom tools for this agent.

DERIVED FROM AGENT.md §5 (Capabilities). When you add a tool here, also
add a row to the §5 table in the same commit.

From hippodb-agent-sdk a Cradle agent takes only the memory tools and
discover_more_tools; every other tool is written here, for this agent. The
SDK's os_* and calc_* tools are not used.

Cradle agents have three tool tiers (see CLAUDE.md → Tool loading):
- Always-on (memory_*, memory_anchor, your custom always-on tools)
- Scope+discovery-gated (most domain tools — the default)
- Escape-hatch (`discover_more_tools` — already provided by SDK)

A project's tools live in ``agent/toolkits/<domain>.py`` and call
``register_tool`` there; every toolkit module is imported at the bottom of this
file (``agent/discovery.py``, CRADLE-DECISIONS.md #67), so a project never edits
this file.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CustomTool:
    """A custom tool definition — name, description, and the callable handler.

    The SDK's tool registry expects richer metadata; this simple shape is the
    starter's bridge to make adding tools trivial. `agent/server.py` registers
    each entry in `TOOLS` with the SDK at startup.
    """

    name: str
    description: str
    handler: Callable[..., object]
    always_on: bool = False
    #: The JSON schema the model sees, when it should not see the capability's own
    #: parameters — the agent's seat, a dataclass. None: derived from ``handler``.
    parameters: Mapping[str, Any] | None = None
    #: ``(principal, model's arguments) -> handler's arguments``, applied by the
    #: adapter before the gate. Raises ``ValueError`` for arguments it will not take.
    arguments: Callable[[Any, dict[str, Any]], dict[str, Any]] | None = None


# ── Phase 1 tools — fill from AGENT.md §5 ────────────────────────────
TOOLS: list[CustomTool] = []


def register_tool(tool: CustomTool) -> None:
    """Append a tool to the registry. Used by tests to verify a tool was added."""
    TOOLS.append(tool)


def tool_names() -> list[str]:
    """Return the names of registered tools, declaration order."""
    return [t.name for t in TOOLS]


# ── Project toolkits ─────────────────────────────────────────────────
# Last, after TOOLS exists: each toolkit imports CustomTool and register_tool
# from here, then registers its tools as it is imported.
from agent.discovery import import_project_toolkits  # noqa: E402

import_project_toolkits()
