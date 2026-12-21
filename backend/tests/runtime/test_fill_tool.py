"""``fill_form`` outside a form, with a bad call, and when recording fails — the turn
goes on and the model is told (CRADLE-DECISIONS.md #100)."""

from __future__ import annotations

import asyncio
import contextvars
from typing import Any

import pytest

from agent.runtime.fill_tool import FillForm
from agent.screens import fills
from agent.screens.description import ScreenForm

FORM = ScreenForm.model_validate({"id": "example_estimate", "fields": [{"name": "part"}]})


async def _in_turn(turn: fills.FillScope, inp: dict[str, Any]) -> Any:
    context = contextvars.copy_context()
    context.run(fills.bind, turn)
    return await asyncio.get_running_loop().create_task(FillForm().execute(inp),
                                                        context=context)


@pytest.mark.asyncio
async def test_with_no_form_open_it_fills_nothing() -> None:
    told = await FillForm().execute({"fields": {"part": "BRK-22"}})
    assert told == {"error": "no form is open on the person's screen"}


@pytest.mark.asyncio
async def test_a_malformed_call_is_explained() -> None:
    turn = fills.FillScope("seat", "person", FORM)
    told = await _in_turn(turn, {"fields": ["part"]})
    assert "fields is an object" in told["error"]
    assert turn.outbox == []


@pytest.mark.asyncio
async def test_a_fill_that_cannot_be_recorded_is_not_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(_turn: fills.FillScope, _kept: dict[str, Any]) -> str:
        raise RuntimeError("database down")

    monkeypatch.setattr(fills, "record", broken)
    turn = fills.FillScope("seat", "person", FORM)
    told = await _in_turn(turn, {"fields": {"part": {"value": "BRK-22"}}})
    assert told == {"error": "the fill could not be recorded; nothing was filled"}
    assert turn.outbox == []
