"""How much a chat run may carry, in and out (``agent/agui/limits.py``): the server
protects itself and the screen rather than trusting a client or a library to."""

from __future__ import annotations

from typing import Any

import pytest
from ag_ui.core import RunAgentInput
from fastapi.testclient import TestClient

from agent.agui import interrupts, limits, run_input
from agent.agui.run_input import AguiTurn
from agent.seats import runs
from agent.services.errors import Invalid


def _body(text: str = "hi", **extra: Any) -> dict[str, Any]:
    return {"threadId": "t", "runId": "r", "tools": [], "context": [], "forwardedProps": {},
            "messages": [{"id": "m1", "role": "user", "content": text}], **extra}


# ── In ──────────────────────────────────────────────────────────────


def test_a_run_past_the_size_cap_is_refused_before_it_is_read(client: TestClient) -> None:
    history = [{"id": f"h{i}", "role": "user", "content": "x" * 1000} for i in range(600)]
    body = _body(messages=[*history, {"id": "m1", "role": "user", "content": "hi"}])
    response = client.post("/api/agui/agent", json=body)
    assert response.status_code == 413
    assert "512 KB" in response.json()["detail"]
    assert client.post("/api/agui/agent", json=_body()).status_code == 200


def test_a_request_that_is_not_a_run_is_refused(client: TestClient) -> None:
    assert client.post("/api/agui/agent", content=b"{not json").status_code == 422
    assert client.post("/api/agui/agent", json={"messages": []}).status_code == 422


def test_a_message_context_or_resume_past_its_cap_is_refused() -> None:
    def read(**body: Any) -> AguiTurn:
        return run_input.read(RunAgentInput.model_validate(_body(**body)))

    read(text="x" * limits.MAX_MESSAGE_CHARS)
    with pytest.raises(Invalid, match="characters"):
        read(text="x" * (limits.MAX_MESSAGE_CHARS + 1))
    many = [{"description": f"c{i}", "value": "v"} for i in range(limits.MAX_CONTEXT + 1)]
    with pytest.raises(Invalid, match="context entries"):
        read(context=many)
    answers = [{"interruptId": f"i{i}", "status": "cancelled"}
               for i in range(limits.MAX_RESUME + 1)]
    with pytest.raises(Invalid, match="interrupts"):
        read(resume=answers)


# ── Out ─────────────────────────────────────────────────────────────


def _item(item_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"id": item_id, "kind": "confirmation", "title": f"Release {item_id}",
            "state": "open", "deadline": "2999-01-01T00:00:00+00:00", "messages": [],
            "proposals": [{"version": 1, "capability": "example_payment_run:release",
                           "arguments": arguments, "reasons": None}]}


@pytest.fixture
def inbox(monkeypatch: pytest.MonkeyPatch) -> dict[str, dict[str, Any]]:
    """Items by id, as the person may read them."""
    items: dict[str, dict[str, Any]] = {}
    monkeypatch.setattr(interrupts.inbox, "get_item", lambda _p, item_id: items[item_id])
    return items


def test_a_run_shows_at_most_its_cap_of_interrupts(inbox: dict[str, Any]) -> None:
    ids = [f"item-{i}" for i in range(limits.MAX_INTERRUPTS + 5)]
    inbox.update({i: _item(i, {"run_id": i}) for i in ids})
    shown = interrupts.waiting_on(object(), ids)  # type: ignore[arg-type]
    assert [i.id for i in shown] == ids[:limits.MAX_INTERRUPTS]
    assert interrupts.beyond_cap(ids) == 5


def test_arguments_too_large_to_show_are_not_sent(inbox: dict[str, Any]) -> None:
    inbox["small"] = _item("small", {"run_id": "RUN-42"})
    inbox["big"] = _item("big", {"note": "x" * (limits.MAX_ARGUMENTS_BYTES + 1)})
    small, big = interrupts.waiting_on(object(), ["small", "big"])  # type: ignore[arg-type]
    assert (small.metadata or {})["arguments"] == {"run_id": "RUN-42"}
    assert (small.metadata or {})["too_large"] is False
    assert (big.metadata or {})["arguments"] is None
    assert (big.metadata or {})["too_large"] is True


def test_a_run_past_the_cap_is_answered_for_what_it_showed(
    inbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = [f"item-{i}" for i in range(limits.MAX_INTERRUPTS + 3)]
    inbox.update({i: _item(i, {}) for i in ids})
    monkeypatch.setattr(runs, "raised_last", lambda _t: ids)
    monkeypatch.setattr(runs, "raised_ever", lambda _t: set(ids))
    monkeypatch.setattr(runs, "answered_message", lambda _t: None)
    later = run_input.read(RunAgentInput.model_validate({**_body(None), "messages": [],
        "resume": [{"interruptId": i, "status": "cancelled"}
                   for i in ids[:limits.MAX_INTERRUPTS]]}))
    told = interrupts.prepare(object(), runs.ChatThread("s", "u", "t"), later)  # type: ignore[arg-type]
    assert "3 more you raised wait in their inbox." in told
