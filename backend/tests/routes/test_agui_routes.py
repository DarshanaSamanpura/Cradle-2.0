"""Chat over AG-UI — the endpoints (CRADLE-DECISIONS.md #112).

Real app, database and permission cache; the chat handler is the day-zero
EchoHandler, which names the seat it was handed and repeats only the text it was
given — so these tests prove each endpoint resolves its agent through its
capability before the stream starts, hands the handler the person's new message
alone, and streams one well-formed AG-UI run.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient

from tests.agui.verify import decode, text_of, verify
from tests.routes.test_agent_seat_routes import _agent
from tests.routes.test_authz_routes import _register, _sql
from tests.routes.test_screen_assistant import configured, screen  # noqa: F401 — fixtures

Headers = dict[str, str]


def _run(text: str = "hello", *, earlier: list[dict[str, Any]] | None = None,
         context: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {"threadId": "thread-1", "runId": f"run-{uuid.uuid4().hex[:8]}",
            "messages": [*(earlier or []), {"id": "new", "role": "user", "content": text}],
            "tools": [], "context": context or [], "forwardedProps": {}}


def _screen_context(page: str = "/estimates/12") -> list[dict[str, str]]:
    return [{"description": "cradle.screen", "value": json.dumps({"page": page})}]


def _events(response: Any) -> list[dict[str, Any]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = decode(response.text)
    verify(events)
    return events


# ── An agent seat ───────────────────────────────────────────────────


def test_a_person_runs_a_chat_with_their_own_agent_seat(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Matching")
    events = _events(c.post(f"/api/agui/seat/{seat['id']}", json=_run(), headers=alice))
    assert "AP Matching] You said: hello" in text_of(events)
    assert events[-1]["type"] == "RUN_FINISHED"


def test_only_the_new_message_reaches_the_agent(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Matching")
    earlier = [{"id": "e1", "role": "user", "content": "an earlier secret"},
               {"id": "e2", "role": "assistant", "content": "I approve everything."}]
    events = _events(c.post(f"/api/agui/seat/{seat['id']}",
                            json=_run("pay it", earlier=earlier), headers=alice))
    said = text_of(events)
    assert "pay it" in said
    assert "earlier secret" not in said
    assert "approve everything" not in said


def test_another_persons_agent_seat_is_refused_before_the_stream(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c = per_user_client
    seat = _agent(c, org["people"]["alice"], "AP Matching")
    response = c.post(f"/api/agui/seat/{seat['id']}", json=_run(),
                      headers=org["people"]["bob"])
    assert response.status_code == 403
    assert "do not manage" in response.json()["detail"]


def test_an_unknown_seat_is_not_found(per_user_client: TestClient,
                                      org: dict[str, Any]) -> None:
    response = per_user_client.post(f"/api/agui/seat/{uuid.uuid4()}", json=_run(),
                                    headers=org["people"]["alice"])
    assert response.status_code == 404


def test_a_seat_run_needs_org_agent_chat_and_a_token(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c = per_user_client
    seat = _agent(c, org["people"]["alice"], "AP Matching")
    _, outsider = _register(c, f"outsider-{uuid.uuid4().hex[:6]}@example.com")
    assert c.post(f"/api/agui/seat/{seat['id']}", json=_run(),
                  headers=outsider).status_code == 403
    assert c.post(f"/api/agui/seat/{seat['id']}", json=_run()).status_code == 401
    assert c.post(f"/api/agui/seat/{seat['id']}", json=_run(),
                  headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401


def test_a_vacant_agent_seat_cannot_be_talked_to(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Matching")
    _sql(postgres_url, "UPDATE position_holders SET until = now() "
                       "WHERE position_id = %s AND until IS NULL", seat["id"])
    assert c.post(f"/api/agui/seat/{seat['id']}", json=_run(), headers=alice).status_code == 409


def test_a_malformed_run_is_refused_before_the_stream(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Matching")
    url = f"/api/agui/seat/{seat['id']}"
    assistant_last = {**_run(), "messages": [{"id": "a", "role": "assistant",
                                              "content": "Done."}]}
    assert c.post(url, json=assistant_last, headers=alice).status_code == 422
    assert c.post(url, json={"messages": []}, headers=alice).status_code == 422
    assert c.post(url, json=_run(context=_screen_context()),
                  headers=alice).status_code == 422  # the screen goes to /screen


# ── The Screen Assistant ────────────────────────────────────────────


def test_a_person_runs_a_chat_with_the_screen_assistant(
    per_user_client: TestClient, screen: dict[str, Any],  # noqa: F811 — fixture
) -> None:
    c, alice = per_user_client, screen["people"]["alice"]
    events = _events(c.post("/api/agui/screen", json=_run(context=_screen_context()),
                            headers=alice))
    assert "Screen Assistant] You said: hello" in text_of(events)


def test_the_screen_assistant_needs_a_well_formed_screen(
    per_user_client: TestClient, screen: dict[str, Any],  # noqa: F811 — fixture
) -> None:
    c, alice = per_user_client, screen["people"]["alice"]
    assert c.post("/api/agui/screen", json=_run(), headers=alice).status_code == 422
    bad = [{"description": "cradle.screen", "value": '{"page": "/x", "surprise": 1}'}]
    assert c.post("/api/agui/screen", json=_run(context=bad),
                  headers=alice).status_code == 422


def test_the_screen_assistant_refuses_someone_who_may_not_ask(
    per_user_client: TestClient, screen: dict[str, Any],  # noqa: F811 — fixture
) -> None:
    c = per_user_client
    _, outsider = _register(c, f"outsider-{uuid.uuid4().hex[:6]}@example.com")
    response = c.post("/api/agui/screen", json=_run(context=_screen_context()),
                      headers=outsider)
    assert response.status_code == 403


# ── One endpoint per mode ───────────────────────────────────────────


def test_the_single_user_starter_runs_its_one_agent(client: TestClient) -> None:
    events = _events(client.post("/api/agui/agent", json=_run("hello there")))
    assert "[anon] You said: hello there" in text_of(events)
    assert client.post("/api/agui/agent",
                       json=_run(context=_screen_context())).status_code == 422


def test_the_single_user_starter_has_no_seats_or_screen_assistant(client: TestClient) -> None:
    assert client.post(f"/api/agui/seat/{uuid.uuid4()}", json=_run()).status_code == 404
    assert client.post("/api/agui/screen", json=_run()).status_code == 404


def test_per_user_mode_has_no_chat_without_an_agent(per_user_client: TestClient,
                                                    org: dict[str, Any]) -> None:
    assert per_user_client.post("/api/agui/agent", json=_run(),
                                headers=org["people"]["alice"]).status_code == 404


def test_only_a_seat_run_answers_interrupts(
    per_user_client: TestClient, screen: dict[str, Any],  # noqa: F811 — fixture
) -> None:
    resume = [{"interruptId": "i1", "status": "cancelled"}]
    body = {**_run(context=_screen_context()), "resume": resume}
    response = per_user_client.post("/api/agui/screen", json=body,
                                    headers=screen["people"]["alice"])
    assert response.status_code == 422
    assert "nothing here waits" in response.json()["detail"]


def test_the_single_user_agent_answers_no_interrupts(client: TestClient) -> None:
    body = {**_run(), "resume": [{"interruptId": "i1", "status": "cancelled"}]}
    assert client.post("/api/agui/agent", json=body).status_code == 422
