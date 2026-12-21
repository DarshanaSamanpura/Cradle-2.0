"""Stand-ins for the network edges of the agent runtime: the LLM and HippoDb.

The SDK's own ``BaseAgent``, ``ToolRegistry`` and ``ToolDiscovery`` run for
real; only what would leave the process is faked, so these tests exercise the
same code path a model's turn takes, with no key and no HippoDb server.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from hippodb_agent.core.llm import LlmResponse, StreamChunk, ToolCall

from agent.toolkits.adapter import ToolResult


class ScriptedLlm:
    """Replies in order: each entry is text, or ``(tool_name, arguments)``."""

    def __init__(self, *script: str | tuple[str, dict[str, Any]]) -> None:
        self._script = list(script)
        self.model = "fake/model"
        self.seen_tools: list[list[str]] = []
        self.seen_systems: list[str] = []
        self.seen_messages: list[list[dict[str, Any]]] = []
        self.seen_models: list[str | None] = []

    def select_model(self, _message: str) -> str:
        return self.model

    def _next(self, system: str, tools: list[dict]) -> LlmResponse:
        self.seen_systems.append(system)
        self.seen_tools.append([t["name"] for t in tools])
        step = self._script.pop(0) if self._script else "done"
        if isinstance(step, tuple):
            name, args = step
            return LlmResponse(tool_calls=[ToolCall(id=f"call-{name}", name=name, input=args)],
                               stop_reason="tool_use")
        return LlmResponse(text=step, stop_reason="end_turn")

    def chat(self, system: str, messages: list, tools: list, model: str | None = None,
             ) -> LlmResponse:
        self.seen_messages.append(list(messages))
        self.seen_models.append(model)
        return self._next(system, tools)

    async def chat_stream(self, system: str, messages: list, tools: list,
                          model: str | None = None) -> Any:
        response = self._next(system, tools)
        for word in response.text.split(" ") if response.text else []:
            yield StreamChunk(delta=word + " ")
        yield StreamChunk(response=response)


class FakeHippo:
    """Answers every HippoDb call with an empty result and records the calls."""

    instances: list[FakeHippo] = []

    def __init__(self, base_url: str = "", fabric: str = "") -> None:
        self.base_url, self.fabric = base_url, fabric
        self.calls: list[str] = []
        self.closed = False
        FakeHippo.instances.append(self)

    async def manifest(self) -> str:
        return ""

    async def close(self) -> None:
        self.closed = True

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)

        async def call(*_args: Any, **_kwargs: Any) -> Any:
            self.calls.append(name)
            return [] if name.startswith(("list", "search", "query", "think")) else {}

        return call


@dataclass
class FakeAdapter:
    """An ``AgentAdapter`` that offers ``tools`` and records who called what."""

    tools_offered: list[Any] = field(default_factory=list)
    calls: list[tuple[Any, str, dict[str, Any]]] = field(default_factory=list)
    unavailable: bool = False
    #: A real agent ``Principal`` instead of a name — what a screen turn needs.
    real: bool = False

    def principal(self, agent_id: str) -> Any:
        if self.unavailable:
            from agent.toolkits.adapter import AgentUnavailable

            raise AgentUnavailable(f"agent {agent_id} holds no live seat")
        if self.real:
            from agent.authz import Principal
            from agent.authz.permissions import Permissions

            return Principal(id=agent_id, kind="agent",
                             permissions=Permissions(on_behalf_only=True))
        return f"principal:{agent_id}"

    def tools(self, _principal: Any) -> list[Any]:
        return list(self.tools_offered)

    def call(self, principal: Any, name: str, arguments: dict[str, Any]) -> ToolResult:
        self.calls.append((principal, name, arguments))
        return ToolResult(ok=True, result={"echo": arguments})
