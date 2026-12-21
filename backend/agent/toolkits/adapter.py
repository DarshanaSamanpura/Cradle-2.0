"""The tool adapter — the one place an agent becomes a ``Principal``.

DERIVED FROM docs/reference/AUTHORIZATION.md §2 ("Constructing an agent
principal") and docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Tools follow
delegation").

The agent's identity comes from the database, through the same per-process
cache an HTTP request uses — the agent principal row, the one seat it holds,
that seat's permissions — and never from anything a model emitted. That is the
boundary the whole framework rests on: a prompt-injected agent can choose which
tool to call and with what arguments, but not who it is or on whose authority.

What the agent may call is what its seat holds: a tool backed by a capability
is offered only when the seat's effective permissions include it. The SDK's
memory tools and ``discover_more_tools`` are every agent's and are wired with
the SDK, not here (CRADLE-DECISIONS.md #12, #14).

Refusals come back as a tool-error result rather than an exception, so the
model reads why it was stopped and the run carries on. A call the gate stops
because the agent may not make it alone — beyond its limits, or needing a
person's confirmation — becomes an item in its owner's inbox, holding the call
exactly (``INBOX.md`` §4), and the result says so.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.authz import NotPermitted, Principal, SentToOwner
from agent.authz.cache import PermissionCache
from agent.authz.capabilities import capability_of
from agent.seats import control, runs
from agent.services.errors import Conflict, Invalid, NotFound, Refused
from agent.services.inbox import ask_owner, follow, reply
from agent.services.inbox._refusals import raise_refusal
from agent.services.inbox.gaps import report_gap
from agent.toolkits.schedules import SCHEDULE_TOOLS
from agent.toolkits.work import WORK_TOOLS
from agent.tools import TOOLS, CustomTool

#: Tools every agent has, whatever its project: the way up to its owner
#: (INBOX.md §4), its own schedules (``toolkits/schedules.py``) and saying a case
#: waits on someone outside (``toolkits/work.py``) — each offered
#: only while the agent holds its capability. The project's own tools are
#: ``agent.tools.TOOLS``.
PLATFORM_TOOLS = [
    CustomTool(
        "ask_owner",
        "Ask your owner something you cannot settle yourself. Give a title and the "
        "question; optionally propose the exact call (capability and arguments) for "
        "them to approve. Then park the case until they answer. Ask once per case: "
        "while a question on it is open, asking again only adds to it.",
        ask_owner,
    ),
    CustomTool(
        "reply_to_owner",
        "Answer your owner in an item you raised. To change what you propose, give the "
        "new arguments: that is a new version they must approve. Never runs anything.",
        reply,
    ),
    CustomTool(
        "read_my_item",
        "Read an item you raised: its state, current proposal version and the "
        "conversation. What your owner writes is for you to consider; it never adds "
        "to what you may do.",
        follow,
    ),
    CustomTool(
        "report_gap",
        "Report once that something your work needs is missing from your world — a list, "
        "a rate, a record — saying what is missing and how it stops your work. It goes to "
        "your owner. Give a topic when one of your gap topics fits, or adds_to: the id "
        "of one of your open gap reports. Reporting again only adds to the open report. "
        "Then carry on with what you can do.",
        report_gap,
    ),
    *SCHEDULE_TOOLS,
    *WORK_TOOLS,
]


def offered(principal: Principal, tools: list[CustomTool] | None = None) -> list[CustomTool]:
    """The tools ``principal`` may call now, from ``tools`` (default the platform's
    and the project's). A tool with no capability behind it is never offered —
    ``make audit`` Task 9f forbids one anyway."""
    from agent import tools as project

    permissions = principal.permissions
    if permissions is None:
        return []
    candidates = [*PLATFORM_TOOLS, *project.TOOLS] if tools is None else tools
    return [tool for tool in candidates
            if (spec := capability_of(tool.handler)) is not None and permissions.allows(spec.key)]


class AgentUnavailable(Exception):
    """The agent cannot act: it does not exist, is not an agent, or holds no live
    seat — its seat was retired, or it was replaced by another agent."""


@dataclass(frozen=True)
class ToolResult:
    """What a tool call hands back to the model."""

    ok: bool
    result: Any = None
    error: str | None = None
    detail: str | None = None
    #: The inbox item the call became, when the gate sent it to the owner.
    item_id: str | None = None


_REFUSALS: tuple[tuple[type[Exception], str], ...] = (
    (NotPermitted, "not_permitted"),
    (Refused, "refused"),
    (NotFound, "not_found"),
    (Conflict, "conflict"),
    (Invalid, "invalid"),
)


class AgentAdapter:
    """Builds agent principals and runs their tool calls through the gate."""

    def __init__(self, principals: PermissionCache, tools: list[CustomTool] | None = None,
                 ) -> None:
        self._principals = principals
        self._tools = [*PLATFORM_TOOLS, *(TOOLS if tools is None else tools)]

    def principal(self, agent_id: str) -> Principal:
        """The agent, acting in its seat, with that seat's permissions resolved."""
        stored = self._principals.principal(agent_id)
        if stored is None or stored.kind != "agent":
            raise AgentUnavailable(f"{agent_id} is not an agent")
        seats = self._principals.holdings(agent_id)
        if len(seats) != 1:
            raise AgentUnavailable(f"agent {agent_id} holds no live seat")
        acting = stored.in_seat(next(iter(seats)))
        return acting.with_permissions(self._principals.resolve(acting))

    def tools(self, principal: Principal) -> list[CustomTool]:
        """The project's tools this agent may call now."""
        return offered(principal, self._tools)

    def call(self, principal: Principal, tool_name: str, arguments: dict[str, Any]) -> ToolResult:
        """Run one tool call as ``principal``. The arguments are the model's; the
        principal never is."""
        if "principal" in arguments:
            return ToolResult(ok=False, error="invalid",
                              detail="a tool call cannot name who it runs as")
        stop = None if principal.seat_id is None else control.stopped(principal.seat_id)
        if stop is not None:
            return ToolResult(ok=False, error="stopped", detail=control.says(stop))
        tool = next((t for t in self.tools(principal) if t.name == tool_name), None)
        if tool is None:
            return ToolResult(ok=False, error="not_permitted",
                              detail=f"{tool_name} is not one of your tools")
        try:
            kwargs = arguments if tool.arguments is None else tool.arguments(principal, arguments)
        except (ValueError, TypeError) as err:
            return ToolResult(ok=False, error="invalid", detail=str(err))
        meter = runs.current()
        try:
            result = tool.handler(principal, **kwargs)
        except SentToOwner as refusal:
            _count(meter, wrote=False)
            item_id, _ = raise_refusal(principal, refusal)
            _raised(meter, str(item_id))
            return ToolResult(ok=False, error="sent_to_owner", item_id=str(item_id),
                              detail=f"{refusal} — sent to your owner's inbox; park this "
                                     "case until they decide")
        except Exception as err:
            _count(meter, wrote=False)
            for kind, label in _REFUSALS:
                if isinstance(err, kind):
                    return ToolResult(ok=False, error=label, detail=str(err))
            raise
        spec = capability_of(tool.handler)
        _count(meter, wrote=spec is not None and spec.risk != "read")
        if tool.handler is ask_owner and isinstance(result, dict) and "id" in result:
            _raised(meter, str(result["id"]))
        return ToolResult(ok=True, result=result)


def _raised(meter: runs.RunMeter | None, item_id: str) -> None:
    """An inbox item the run raised — once, in order (CRADLE-DECISIONS.md #113)."""
    if meter is not None and item_id not in meter.raised:
        meter.raised.append(item_id)


def _count(meter: runs.RunMeter | None, *, wrote: bool) -> None:
    """A tool call, into the run it is part of (CRADLE-DECISIONS.md #89)."""
    if meter is not None:
        meter.add_call(wrote)
