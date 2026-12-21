"""The model client, counted — each round and its tokens, into the current run.

DERIVED FROM CRADLE-DECISIONS.md #89, #90 and #92. Wraps whatever ``build_llm``
returns (one model or the router) and passes everything through. Before each round
of an agent seat's run it refuses the round when the seat has been stopped
(``AgentStopped``) or stops at its compute cap (``ComputeExhausted``); after each round it
adds the round's input and output tokens, as the provider reported them, to the
run (``agent/seats/runs.py``) and to the seat's ``tokens`` ledger. Outside a run
— the setup assistant, a person's own chat — it neither checks nor counts. The
router's own short call to choose a model is not counted.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from agent.authz import compute
from agent.seats import control, runs


class MeteredLlm:
    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def chat(self, *args: Any, **kwargs: Any) -> Any:
        meter = runs.current()
        _check(meter)
        response = self._inner.chat(*args, **kwargs)
        _count(meter, response)
        return response

    async def chat_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        meter = runs.current()
        await asyncio.to_thread(_check, meter)
        async for chunk in self._inner.chat_stream(*args, **kwargs):
            if chunk.response is not None:
                await asyncio.to_thread(_count, meter, chunk.response)
            yield chunk


def _check(meter: runs.RunMeter | None) -> None:
    if meter is None or meter.principal is None:
        return
    stop = control.stopped(meter.seat_id)
    if stop is not None:
        raise control.AgentStopped(stop)
    over = compute.exhausted(meter.seat_id, getattr(meter.principal, "permissions", None))
    if over is not None:
        raise compute.ComputeExhausted(over)


def _count(meter: runs.RunMeter | None, response: Any) -> None:
    if meter is None:
        return
    tokens_in = int(getattr(response, "input_tokens", 0) or 0)
    tokens_out = int(getattr(response, "output_tokens", 0) or 0)
    meter.add_round(tokens_in, tokens_out)
    compute.record(meter.seat_id, tokens_in + tokens_out)
