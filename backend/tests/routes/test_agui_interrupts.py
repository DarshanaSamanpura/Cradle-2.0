"""Approvals and questions answered in the chat, as AG-UI interrupts
(CRADLE-DECISIONS.md #113) — end to end.

Real app, database, gate and inbox; the reference chat handler with a scripted
model. AP Payment Preparation is an agent seat under Alice: releasing a payment run
is irreversible, so the gate sends it to her inbox — and, when she is the one
chatting, the run ends waiting on her.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.agui.interrupts import ANSWERED
from agent.runtime import session as session_mod
from agent.runtime.chat_handler import SdkChatHandler
from agent.settings import Settings
from tests.agui.verify import decode, text_of, verify
from tests.routes.test_authz_routes import _sql
from tests.runtime.fakes import FakeHippo, ScriptedLlm

Headers = dict[str, str]


@pytest.fixture
def model(per_user_client: TestClient, inbox_org: dict[str, Any],
          monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, ScriptedLlm]]:
    """The reference handler, its model scripted per test."""
    import hippodb_agent.memory.client as client_mod

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    from agent.toolkits import adapter as adapter_mod
    from tests.fixtures.services import ap

    box = {"llm": ScriptedLlm()}
    monkeypatch.setattr(adapter_mod, "TOOLS", ap.TOOLS)  # the chat route's adapter offers them
    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    monkeypatch.setattr(session_mod, "build_llm", lambda _s, _m="": box["llm"])
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    app = per_user_client.app
    before = app.state.handler
    app.state.handler = SdkChatHandler(Settings())
    yield box
    app.state.handler = before


def _run(thread: str, message: str | None = "release run 42", mid: str = "m1",
         resume: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    messages = [] if message is None else [{"id": mid, "role": "user", "content": message}]
    body: dict[str, Any] = {"threadId": thread, "runId": uuid.uuid4().hex, "messages": messages,
                            "tools": [], "context": [], "forwardedProps": {}}
    if resume is not None:
        body["resume"] = resume
    return body


def _post(c: TestClient, org: dict[str, Any], auth: Headers, body: dict[str, Any]) -> Any:
    return c.post(f"/api/agui/seat/{org['payments']['id']}", json=body, headers=auth)


def _events(response: Any) -> list[dict[str, Any]]:
    assert response.status_code == 200, response.text
    events = decode(response.text)
    verify(events)
    return events


def _interrupts(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    outcome = events[-1].get("outcome")
    return [] if outcome is None else list(outcome["interrupts"])


def _release(llm: dict[str, ScriptedLlm], *after: str) -> None:
    llm["llm"] = ScriptedLlm(("release_payment_run", {"run_id": "RUN-42"}),
                             "It needs your approval.", *after)


def _state(url: str, item: str) -> str:
    return str(_sql(url, "SELECT state FROM inbox_items WHERE id = %s", item)[0]["state"])


def _executions(url: str, item: str) -> int:
    return len(_sql(url, "SELECT 1 FROM inbox_executions WHERE item_id = %s", item))


def test_a_held_call_ends_the_run_waiting_on_the_person_and_approving_runs_it(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],
    postgres_url: str,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    _release(model, "Released.")
    first = _events(_post(c, inbox_org, alice, _run("t-approve")))
    [waiting] = _interrupts(first)
    assert (waiting["reason"], waiting["metadata"]["kind"]) == ("confirmation", "confirmation")
    assert waiting["metadata"]["arguments"] == {"run_id": "RUN-42"}
    assert waiting["expiresAt"] and waiting["responseSchema"]["required"] == [
        "decision", "version"]
    assert _state(postgres_url, waiting["id"]) == "open"  # the inbox holds it

    approve = {"interruptId": waiting["id"], "status": "resolved",
               "payload": {"decision": "approve", "version": waiting["metadata"]["version"]}}
    second = _events(_post(c, inbox_org, alice, _run("t-approve", resume=[approve])))
    assert "outcome" not in second[-1]
    assert text_of(second) == "Released."
    assert _state(postgres_url, waiting["id"]) == "approved"
    told = model["llm"].seen_messages[-1][-1]["content"]
    assert ANSWERED in str(told) and "approved, and it ran." in str(told)
    assert "release run 42" not in str(told)  # the message sent again is not answered twice

    # The same answer again is recognised, never run twice.
    model["llm"] = ScriptedLlm("Already done.")
    _events(_post(c, inbox_org, alice, _run("t-approve", resume=[approve])))
    assert _executions(postgres_url, waiting["id"]) == 1


def test_not_now_leaves_it_in_the_inbox_and_the_chat_goes_on(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],
    postgres_url: str,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    _release(model, "Fine, later.", "Hello again.")
    [waiting] = _interrupts(_events(_post(c, inbox_org, alice, _run("t-later"))))

    unanswered = _post(c, inbox_org, alice, _run("t-later", "something else", "m2"))
    assert unanswered.status_code == 422
    assert waiting["id"] in unanswered.json()["detail"]

    later = {"interruptId": waiting["id"], "status": "cancelled"}
    _events(_post(c, inbox_org, alice, _run("t-later", "not now", "m2", resume=[later])))
    assert _state(postgres_url, waiting["id"]) == "open"
    told = str(model["llm"].seen_messages[-1][-1]["content"])
    assert "it waits in their inbox" in told and "not now" in told

    assert _events(_post(c, inbox_org, alice, _run("t-later", "hi", "m3"))) is not None


def test_a_resume_must_name_this_threads_interrupts(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    model["llm"] = ScriptedLlm("Hi.")
    stranger = {"interruptId": str(uuid.uuid4()), "status": "cancelled"}
    response = _post(c, inbox_org, alice, _run("t-stranger", resume=[stranger]))
    assert response.status_code == 422
    assert "not an interrupt of this thread" in response.json()["detail"]
    bad = {"interruptId": str(uuid.uuid4()), "status": "resolved", "payload": {"x": 1}}
    assert _post(c, inbox_org, alice, _run("t-stranger", resume=[bad])).status_code == 422


def test_a_question_is_answered_in_the_chat(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],
    postgres_url: str,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    model["llm"] = ScriptedLlm(
        ("ask_owner", {"title": "Which run?", "question": "Run 41 or run 42?"}),
        "I asked you.", "Thanks, run 42 it is.")
    [waiting] = _interrupts(_events(_post(c, inbox_org, alice, _run("t-ask", "pay it"))))
    assert waiting["reason"] == "input_required"
    assert waiting["message"] == "Which run?\n\nRun 41 or run 42?"

    answer = {"interruptId": waiting["id"], "status": "resolved",
              "payload": {"answer": "Run 42"}}
    _events(_post(c, inbox_org, alice, _run("t-ask", None, resume=[answer])))
    said = _sql(postgres_url, "SELECT body FROM inbox_messages WHERE item_id = %s "
                              "AND author_kind = 'person'", waiting["id"])
    assert [m["body"] for m in said] == ["Run 42"]
    assert 'they answered: "Run 42"' in str(model["llm"].seen_messages[-1][-1]["content"])


def test_only_the_person_an_item_is_addressed_to_is_asked_in_the_chat(
    inbox_org: dict[str, Any], per_user_client: TestClient, model: dict[str, Any],
) -> None:
    from agent.agui.interrupts import waiting_on

    c, alice = per_user_client, inbox_org["people"]["alice"]
    _release(model)
    [waiting] = _interrupts(_events(_post(c, inbox_org, alice, _run("t-who"))))
    assert waiting_on(_person(c, inbox_org["people"]["bob"]), [waiting["id"]]) == []
    assert [i.id for i in waiting_on(_person(c, alice), [waiting["id"]])] == [waiting["id"]]


def _person(c: TestClient, auth: Headers) -> Any:
    """The person, acting in their seat, as a request resolves them."""
    from agent.routes.identity import choose_seat

    response = c.get("/api/me", headers=auth)
    assert response.status_code == 200, response.text
    principals = c.app.state.principals  # type: ignore[attr-defined]
    stored = principals.principal(str(response.json()["user_id"]))
    caller = stored.in_seat(choose_seat(principals.holdings(stored.id), None))
    return caller.with_permissions(principals.resolve(caller))


def test_an_item_decided_in_the_inbox_meanwhile_resumes_as_decided(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],
    postgres_url: str,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    _release(model, "Noted.")
    [waiting] = _interrupts(_events(_post(c, inbox_org, alice, _run("t-inbox"))))
    decided = c.post(f"/api/inbox/{waiting['id']}/decision", headers=alice,
                     json={"decision": "reject", "note": "not this week"})
    assert decided.status_code == 200, decided.text

    approve = {"interruptId": waiting["id"], "status": "resolved",
               "payload": {"decision": "approve", "version": waiting["metadata"]["version"]}}
    _events(_post(c, inbox_org, alice, _run("t-inbox", resume=[approve])))
    assert _state(postgres_url, waiting["id"]) == "rejected"
    assert _executions(postgres_url, waiting["id"]) == 0
    assert "already rejected in the inbox" in str(model["llm"].seen_messages[-1][-1]["content"])
