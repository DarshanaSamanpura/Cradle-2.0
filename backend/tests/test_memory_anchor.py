"""Tests for the MemoryAnchor tool — Cradle's generic anchoring primitive.

Pinned properties:

  • Schema is fully generic — no domain words leak into the tool
    description (smoke check). Domain vocabulary lives in
    agent/seed/anchors.py and the role prompt, not here.
  • Default edge_type=IS_A, default weight=0.8.
  • LLM-supplied edge_type and weight pass through unmodified.
  • Anchor failures (network, server 4xx) DON'T fail the LLM turn.
  • Missing 'from' or 'to' → graceful error, no link() call attempted.

The tool is exercised with a fake HippoClient that captures the
hippo.link() call args.
"""

from __future__ import annotations

import pytest

from agent.memory_anchor import MemoryAnchor, get_memory_anchor_tools

# ─── Fake hippo client ─────────────────────────────────────────────


class _CapturingHippo:
    def __init__(self, raise_exc: Exception | None = None,
                 response: dict | None = None):
        self.calls: list[dict] = []
        self._raise_exc = raise_exc
        self._response = response or {
            "id": "edge-1",
            "weight": 0.8,
            "edgeType": "IS_A",
            "edgeStatus": "CONSOLIDATED",
        }

    async def link(self, from_label, to_label, *,
                   weight=0.5, description=None,
                   edge_type=None, edge_status=None) -> dict:
        self.calls.append({
            "from": from_label, "to": to_label,
            "weight": weight, "description": description,
            "edge_type": edge_type, "edge_status": edge_status,
        })
        if self._raise_exc is not None:
            raise self._raise_exc
        return {**self._response, "from": from_label, "to": to_label,
                "weight": weight, "edgeType": edge_type or "IS_A"}


# ─── Schema invariants ─────────────────────────────────────────────


def test_schema_advertises_generic_fields() -> None:
    schema = MemoryAnchor.input_schema
    props = schema["properties"]
    for f in ("from", "to", "edge_type", "weight", "description"):
        assert f in props, f"schema missing field {f!r}"
    assert schema["required"] == ["from", "to"]


def test_schema_has_no_domain_vocabulary() -> None:
    """The tool stays generic — domain seeds like 'bank account' must
    not appear in the description. That vocabulary is per-agent and
    lives in seed/anchors.py + the role prompt."""
    desc = MemoryAnchor.description.lower()
    for forbidden in ("bank account", "household task", "savings goal",
                      "meal planning", "loan", "budget"):
        assert forbidden not in desc, (
            f"tool description leaks domain word {forbidden!r} — "
            f"that belongs in agent/seed/anchors.py, not the tool")


def test_get_memory_anchor_tools_returns_instance() -> None:
    tools = get_memory_anchor_tools()
    assert len(tools) == 1
    assert isinstance(tools[0], MemoryAnchor)
    assert tools[0].name == "memory_anchor"


# ─── Default behavior ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_default_edge_type_is_is_a_and_weight_is_0_8() -> None:
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo()

    result = await tool.execute({"from": "X", "to": "Y"})

    call = tool.hippo.calls[0]
    assert call["edge_type"] == "IS_A"
    assert call["weight"] == 0.8
    assert result["anchored"] is True


@pytest.mark.asyncio
async def test_explicit_edge_type_and_weight_pass_through() -> None:
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo()

    await tool.execute({
        "from": "Sister Asha", "to": "family management",
        "edge_type": "PART_OF", "weight": 0.7,
    })

    call = tool.hippo.calls[0]
    assert call["edge_type"] == "PART_OF"
    assert call["weight"] == 0.7


@pytest.mark.asyncio
async def test_edge_type_normalized_to_uppercase() -> None:
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo()

    await tool.execute({"from": "x", "to": "y", "edge_type": "is_a"})
    assert tool.hippo.calls[0]["edge_type"] == "IS_A"


@pytest.mark.asyncio
async def test_default_description_constructed_from_args() -> None:
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo()

    await tool.execute({"from": "X", "to": "Y"})
    assert "X IS_A Y" in tool.hippo.calls[0]["description"]


# ─── Validation + error tolerance ──────────────────────────────────


@pytest.mark.asyncio
async def test_missing_from_returns_error_no_link_call() -> None:
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo()

    result = await tool.execute({"to": "bank account"})
    assert "error" in result
    assert tool.hippo.calls == []


@pytest.mark.asyncio
async def test_missing_to_returns_error() -> None:
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo()

    result = await tool.execute({"from": "x"})
    assert "error" in result
    assert tool.hippo.calls == []


@pytest.mark.asyncio
async def test_non_numeric_weight_returns_error_no_link_call() -> None:
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo()

    result = await tool.execute({"from": "x", "to": "y", "weight": "high"})
    assert "error" in result
    assert tool.hippo.calls == []


@pytest.mark.asyncio
async def test_link_failure_is_non_fatal() -> None:
    """If hippo.link() raises (network error, server 4xx), the tool
    returns {anchored: False, error: ...} — must NOT raise. Otherwise
    the LLM's turn fails AFTER memory_remember already stored the
    concept, leaving the user with a misleading 'failed' message."""
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo(raise_exc=RuntimeError("connection refused"))

    result = await tool.execute({"from": "x", "to": "y"})

    assert result["anchored"] is False
    assert "error" in result
    assert "connection refused" in result["error"]
    assert len(tool.hippo.calls) == 1


@pytest.mark.asyncio
async def test_whitespace_in_args_stripped() -> None:
    tool = MemoryAnchor()
    tool.hippo = _CapturingHippo()

    await tool.execute({"from": "  X  ", "to": " Y "})
    call = tool.hippo.calls[0]
    assert call["from"] == "X"
    assert call["to"] == "Y"
