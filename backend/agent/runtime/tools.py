"""The tools an agent's model sees, and how a call reaches the gate.

DERIVED FROM CLAUDE.md → "Tool loading", CRADLE-DECISIONS.md #12, #14 and
docs/reference/AUTHORIZATION.md §2.

From the SDK an agent takes only the memory tools and ``discover_more_tools``
(plus Cradle's ``memory_anchor``). Every other tool is a project
``CustomTool`` whose handler is a ``@requires`` function; ``GatedTool`` offers
it to the model with a schema read from the handler's signature and runs each
call through ``AgentAdapter.call`` as the agent — off the event loop, since
capabilities are synchronous and open their own transactions.
"""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
import types
import typing
from collections.abc import Callable
from typing import Any

from hippodb_agent.tools.base import BaseTool

from agent.tools import CustomTool

#: Runs one call as the agent: (tool name, arguments) -> ToolResult.
Caller = Callable[[str, dict[str, Any]], Any]

_JSON_TYPES: dict[Any, str] = {
    str: "string", int: "integer", float: "number", bool: "boolean",
    list: "array", tuple: "array", dict: "object",
}


def _json_type(annotation: Any) -> str | None:
    """The JSON schema type for a parameter's annotation, or None to leave it open."""
    origin = typing.get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        options = [a for a in typing.get_args(annotation) if a is not type(None)]
        return _json_type(options[0]) if len(options) == 1 else None
    return _JSON_TYPES.get(origin or annotation)


def input_schema(handler: Callable[..., Any]) -> dict[str, Any]:
    """A JSON schema for the handler's parameters after ``principal``.

    Required = no default. Parameters are typed only; what each means belongs in
    the ``CustomTool``'s description, which the model reads.
    """
    target = inspect.unwrap(handler)
    try:
        hints = typing.get_type_hints(target)
    except (NameError, TypeError):
        hints = {}
    params = list(inspect.signature(target).parameters.values())[1:]  # skip principal
    properties: dict[str, Any] = {}
    required: list[str] = []
    for p in params:
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        kind = _json_type(hints.get(p.name, p.annotation))
        properties[p.name] = {"type": kind} if kind else {}
        if p.default is p.empty:
            required.append(p.name)
    return {"type": "object", "properties": properties, "required": required}


class GatedTool(BaseTool):
    """A project tool as the SDK sees it; every call goes through the gate."""

    def __init__(self, tool: CustomTool, call: Caller,
                 on_call: Callable[[], object] | None = None) -> None:
        super().__init__()
        self.name = tool.name
        self.description = tool.description
        #: Sent every turn rather than surfaced by discovery (``CustomTool.always_on``).
        self.always_on = tool.always_on
        self.input_schema = (dict(tool.parameters) if tool.parameters is not None
                             else input_schema(tool.handler))
        self._call = call
        self._on_call = on_call

    async def execute(self, inp: dict) -> Any:
        if self._on_call is not None:
            self._on_call()  # e.g. renew the seat's claim on a long run
        result = await asyncio.to_thread(self._call, self.name, dict(inp))
        if dataclasses.is_dataclass(result) and not isinstance(result, type):
            return dataclasses.asdict(result)
        return result


def sdk_tools(discover_more: bool = True) -> list[BaseTool]:
    """What every agent takes from the SDK: the memory tools, the escape hatch
    (unless the agent's tools are fixed — a form turn, #101), and Cradle's
    ``memory_anchor``. Never ``os_*`` or ``calc_*`` (#12)."""
    from hippodb_agent.tools.builtin import get_builtin_tools

    from agent.memory_anchor import get_memory_anchor_tools

    return [*get_builtin_tools(include_discover_more=discover_more),
            *get_memory_anchor_tools()]
