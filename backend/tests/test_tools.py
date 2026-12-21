"""Custom tool registry contract tests."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

from agent import tools as tools_mod
from agent.tools import CustomTool, register_tool, tool_names


def test_register_and_list_tool() -> None:
    # Snapshot then restore — keep tests independent.
    saved = list(tools_mod.TOOLS)
    try:
        tools_mod.TOOLS.clear()
        register_tool(CustomTool(name="echo", description="echoes input", handler=lambda x: x))
        register_tool(
            CustomTool(name="upper", description="upper-cases", handler=str.upper, always_on=True)
        )
        assert tool_names() == ["echo", "upper"]
        assert tools_mod.TOOLS[1].always_on is True
    finally:
        tools_mod.TOOLS.clear()
        tools_mod.TOOLS.extend(saved)


def test_custom_tool_is_frozen() -> None:
    t = CustomTool(name="x", description="d", handler=lambda: None)
    import pytest

    with pytest.raises(FrozenInstanceError):
        t.name = "y"  # type: ignore[misc]


def test_handler_is_callable() -> None:
    t = CustomTool(name="add", description="adds", handler=lambda a, b: a + b)
    assert t.handler(2, 3) == 5
