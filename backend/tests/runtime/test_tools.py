"""The tools an agent's model sees: schemas read from handlers, gated calls."""

from __future__ import annotations

from typing import Any

import pytest

from agent.authz import Principal, requires
from agent.runtime.tools import GatedTool, input_schema, sdk_tools
from agent.toolkits.adapter import ToolResult
from agent.tools import CustomTool


def _plain(principal: Principal, invoice_id: str, amount: float, note: str | None = None,
           tags: list[str] | None = None, urgent: bool = False, *rest: Any,
           **extra: Any) -> dict[str, Any]:
    return {}


@requires("example_runtime_test:read", risk="read")
def _capability(principal: Principal, invoice_id: str, count: int = 1) -> dict[str, Any]:
    """A decorated capability: the schema comes from the function it wraps."""
    return {}


def test_schema_types_each_parameter_after_the_principal() -> None:
    schema = input_schema(_plain)
    assert schema["type"] == "object"
    assert schema["properties"] == {
        "invoice_id": {"type": "string"}, "amount": {"type": "number"},
        "note": {"type": "string"}, "tags": {"type": "array"},
        "urgent": {"type": "boolean"},
    }
    assert schema["required"] == ["invoice_id", "amount"]
    assert "principal" not in schema["properties"]


def test_schema_sees_through_requires() -> None:
    schema = input_schema(_capability)
    assert schema["properties"] == {"invoice_id": {"type": "string"},
                                    "count": {"type": "integer"}}
    assert schema["required"] == ["invoice_id"]


def test_schema_leaves_an_unknown_or_ambiguous_type_open() -> None:
    def handler(principal: Principal, blob: object, either: int | str) -> None:
        return None

    assert input_schema(handler)["properties"] == {"blob": {}, "either": {}}


@pytest.mark.asyncio
async def test_a_gated_call_goes_through_the_caller_and_returns_a_plain_dict() -> None:
    seen: list[tuple[str, dict[str, Any]]] = []
    renewed: list[bool] = []

    def call(name: str, arguments: dict[str, Any]) -> ToolResult:
        seen.append((name, arguments))
        return ToolResult(ok=False, error="sent_to_owner", item_id="item-1", detail="waiting")

    tool = GatedTool(CustomTool("read_invoice", "Read one invoice.", _capability), call,
                     on_call=lambda: renewed.append(True))
    assert tool.to_schema()["name"] == "read_invoice"
    assert tool.to_schema()["input_schema"]["required"] == ["invoice_id"]

    result = await tool.execute({"invoice_id": "4471"})

    assert seen == [("read_invoice", {"invoice_id": "4471"})]
    assert renewed == [True]
    assert result == {"ok": False, "result": None, "error": "sent_to_owner",
                      "detail": "waiting", "item_id": "item-1"}


@pytest.mark.asyncio
async def test_a_gated_call_passes_a_non_dataclass_result_through() -> None:
    tool = GatedTool(CustomTool("t", "d", _capability), lambda _n, _a: {"raw": True})
    assert await tool.execute({"invoice_id": "1"}) == {"raw": True}


def test_from_the_sdk_an_agent_takes_only_memory_tools_and_the_escape_hatch() -> None:
    names = {t.name for t in sdk_tools()}
    assert "discover_more_tools" in names and "memory_anchor" in names
    assert all(n.startswith("memory_") or n == "discover_more_tools" for n in names)
    assert not any(n.startswith(("os_", "calc_")) for n in names)
