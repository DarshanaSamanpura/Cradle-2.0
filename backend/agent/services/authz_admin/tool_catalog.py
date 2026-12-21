"""The tools the agent has — read live from the code, for administrators to see.

Two sources (decided 2026-10-01, ``CRADLE-DECISIONS.md`` #12):

- **From hippodb-agent-sdk, the memory tools and ``discover_more_tools`` only.**
  The SDK's ``os_*`` and ``calc_*`` tools are not part of a Cradle agent.
- **Every other tool is the project's**: ``agent/tools.py``'s ``TOOLS`` and
  Cradle's own ``memory_anchor``.

Tools are agent scope, not human: nothing here grants or enforces one, and they
are not stored in the database. A Buddy's tools will follow the capabilities its
owner delegates to it, once agent principals exist (AUTHORIZATION.md §2).
"""

from __future__ import annotations

from typing import Any

import hippodb_agent
from hippodb_agent.tools.builtin import get_builtin_tools
from hippodb_agent.tools.discovery import ALWAYS_ON_TOOLS

from agent import paging
from agent import tools as project_tools
from agent.authz import Principal, requires
from agent.authz.capabilities import capability_of
from agent.memory_anchor import get_memory_anchor_tools
from agent.paging import Page, PageRequest
from agent.seed.bridges import all_bridges

_DISCOVERY_TOOL = "discover_more_tools"

# memory_anchor is made always-on through RoleConfig.always_on_tools in
# agent/chat.py, not through anything on the tool itself.
_PROJECT_ALWAYS_ON = frozenset({"memory_anchor"})


def _kept_from_sdk(name: str) -> bool:
    return name.startswith("memory_") or name == _DISCOVERY_TOOL


def _parameters(schema: dict[str, Any]) -> list[dict[str, Any]]:
    required = set(schema.get("required", []))
    return [
        {"name": name, "type": spec.get("type"), "description": spec.get("description"),
         "required": name in required}
        for name, spec in schema.get("properties", {}).items()
    ]


def _entry(name: str, description: str, *, source: str, always_on: bool,
           schema: dict[str, Any] | None, capability: str | None,
           surfaced_by: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "source": source,
        "always_on": always_on,
        "parameters": _parameters(schema or {}),
        "capability": capability,
        "surfaced_by": surfaced_by.get(name, []),
    }


def _bridges() -> dict[str, list[dict[str, Any]]]:
    """The concepts that surface each tool, from the declared seed. Bridges the
    agent learns at runtime live in each fabric and are not read here."""
    out: dict[str, list[dict[str, Any]]] = {}
    for b in all_bridges():
        out.setdefault(b.tool_name, []).append({"concept": b.concept_label, "weight": b.weight})
    return out


@requires("authz_tool:list", risk="read")
def list_tools(principal: Principal, page: PageRequest | None = None) -> Page:
    """Every tool the agent has, a page at a time: the SDK's memory tools first,
    then the project's own."""
    surfaced_by = _bridges()
    sdk = f"hippodb-agent-sdk {hippodb_agent.__version__}"
    found = [
        _entry(t.name, t.description, source=sdk, always_on=t.name in ALWAYS_ON_TOOLS,
               schema=t.input_schema, capability=None, surfaced_by=surfaced_by)
        for t in get_builtin_tools(include_discover_more=True) if _kept_from_sdk(t.name)
    ]
    found += [
        _entry(t.name, t.description, source="project", always_on=t.name in _PROJECT_ALWAYS_ON,
               schema=t.input_schema, capability=None, surfaced_by=surfaced_by)
        for t in get_memory_anchor_tools()
    ]
    for tool in project_tools.TOOLS:
        spec = capability_of(tool.handler)
        found.append(_entry(tool.name, tool.description, source="project",
                            always_on=tool.always_on, schema=None,
                            capability=None if spec is None else spec.key,
                            surfaced_by=surfaced_by))
    return paging.page_list(sorted(found, key=_order), page or PageRequest(), _order)


def _order(tool: Any) -> list[Any]:
    return [tool["source"] == "project", tool["name"]]
