"""Chatting with your own buddy over AG-UI, ``POST /api/agui/buddy``
(CRADLE-DECISIONS.md #114, Major Task 3 of the buddy plan) — end to end.

Real app, database, gate and inbox; the reference chat handler with a scripted
model. Alice acts in the AP Accountant's seat, whose group may release payment runs
— irreversible, so her buddy's release goes to her for approval, answered in the
chat like any seat's (#113)."""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from agent.services.buddies import NO_ACCESS
from agent.services.buddies.own import NO_BUDDY
from tests.events.conftest import wait_until
from tests.routes.test_agui_interrupts import (  # noqa: F401 — the fixture
    _events,
    _executions,
    _interrupts,
    _run,
    _state,
    model,
)
from tests.routes.test_authz_routes import _sql
from tests.routes.test_buddies import _buddy, _switch, _uid
from tests.routes.test_org_chart_routes import _seat_group
from tests.runtime.fakes import ScriptedLlm

Headers = dict[str, str]
URL = "/api/agui/buddy"


def _may_chat(c: TestClient, org: dict[str, Any], box: dict[str, Any],
              *script: str | tuple[str, dict[str, Any]]) -> None:
    """Alice may chat; her buddy's session keeps the model it opened with, so the
    script is set first, after the reply to the probe that waits for the grant."""
    box["llm"] = ScriptedLlm("probe answered", *script)
    _seat_group(c, org["admin"], org["seats"]["ap"], "buddy:chat")
    assert wait_until(lambda: c.post(URL, json=_run("t-probe", "hi"),
                                     headers=org["people"]["alice"]).status_code == 200)


def test_a_person_talks_to_their_own_buddy_with_their_seats_tools(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],  # noqa: F811
    postgres_url: str,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    _may_chat(c, inbox_org, model, "Hello Alice.")
    events = _events(c.post(URL, json=_run("t-hello", "hello"), headers=alice))
    assert events[-1]["type"] == "RUN_FINISHED"

    me = _uid(postgres_url, "alice@example.com")
    buddy = _buddy(postgres_url, me)
    assert buddy is not None
    ran = _sql(postgres_url, "SELECT requested_by::text AS by FROM seat_runs "
                             "WHERE seat_id = %s AND agui_thread_id = 't-hello'", buddy["id"])
    assert [r["by"] for r in ran] == [me]  # her own buddy, recorded as asked by her

    system, tools = model["llm"].seen_systems[-1], model["llm"].seen_tools[-1]
    assert "Only when asked" in system and "methods, preferences" in system
    assert "schedule_my_work" not in tools  # never its own schedules (its seat's tools: next test)


def test_an_approval_its_call_needs_is_answered_in_the_chat_as_the_person(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],  # noqa: F811
    postgres_url: str,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    _may_chat(c, inbox_org, model, ("release_payment_run", {"run_id": "RUN-42"}),
              "It needs your approval.", "Released.")
    [waiting] = _interrupts(_events(c.post(URL, json=_run("t-buddy"), headers=alice)))
    me = _uid(postgres_url, "alice@example.com")
    addressed = _sql(postgres_url, "SELECT p.implicit_for::text AS person FROM inbox_items i "
                                   "JOIN positions p ON p.id = i.addressed_to WHERE i.id = %s",
                     waiting["id"])
    assert addressed[0]["person"] == me  # to her personal seat — seen in her AP seat too

    approve = {"interruptId": waiting["id"], "status": "resolved",
               "payload": {"decision": "approve", "version": waiting["metadata"]["version"]}}
    second = _events(c.post(URL, json=_run("t-buddy", resume=[approve]), headers=alice))
    assert "outcome" not in second[-1]
    assert _state(postgres_url, waiting["id"]) == "approved"
    assert _executions(postgres_url, waiting["id"]) == 1
    ran = _sql(postgres_url, "SELECT acting_seat::text AS seat FROM inbox_executions "
                             "WHERE item_id = %s", waiting["id"])
    assert ran[0]["seat"] == inbox_org["seats"]["ap"]  # run as Alice, in her AP seat


def test_without_buddy_chat_they_are_told_to_ask_their_administrator(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    refused = per_user_client.post(URL, json=_run("t-no"), headers=inbox_org["people"]["bob"])
    assert refused.status_code == 403
    assert refused.json()["detail"] == NO_ACCESS


def test_someone_with_no_buddy_is_told_so(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    answer = per_user_client.post(URL, json=_run("t-none"), headers=inbox_org["admin"])
    assert answer.status_code == 409, answer.text
    assert answer.json()["detail"] == NO_BUDDY


def test_a_switched_off_buddy_says_it_is_paused(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],  # noqa: F811
    postgres_url: str,
) -> None:
    from agent.seats import buddies

    c, alice = per_user_client, inbox_org["people"]["alice"]
    _may_chat(c, inbox_org, model)
    _switch(postgres_url, "person", _uid(postgres_url, "alice@example.com"), False,
            _uid(postgres_url, "admin@example.com"))
    buddies.ensure_buddies()
    events = _events(c.post(URL, json=_run("t-off", "hello"), headers=alice))
    assert (events[-1]["type"], events[-1]["code"]) == ("RUN_ERROR", "stopped")
    assert buddies.STOP_REASON in events[-1]["message"]


def _from_screen(thread: str, message: str) -> dict[str, Any]:
    body = _run(thread, message)
    body["context"] = [{"description": "cradle.screen",
                        "value": json.dumps({"page": "/estimates/12"})}]
    return body


def test_from_a_screen_it_consults_the_screen_assistant_as_the_person(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],  # noqa: F811
    postgres_url: str,
) -> None:
    c, admin, alice = per_user_client, inbox_org["admin"], inbox_org["people"]["alice"]
    marked = c.put(f"/api/org/positions/{inbox_org['seats']['root']}/system-administrator",
                   headers=admin)
    assert marked.status_code == 200, marked.text
    _seat_group(c, admin, inbox_org["seats"]["ap"], "org_screen_assistant:ask")
    _may_chat(c, inbox_org, model, ("ask_screen_assistant", {}),
              "Open Parts from the menu.", "")
    body = _from_screen("t-panel", "How do I add a part?")
    events = _events(c.post(URL, json=body, headers=alice))

    [started] = [e for e in events if e["type"] == "SUBAGENT_STARTED"]
    attributed = "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT"
                         and e.get("subagentRunId") == started["subagentRunId"])
    assert attributed == "Open Parts from the menu."
    ran = _sql(postgres_url, "SELECT r.requested_by::text AS by, r.agui_thread_id AS thread, "
                             "r.agui_run_id AS run FROM seat_runs r JOIN positions p "
                             "ON p.id = r.seat_id WHERE p.seat_kind = 'screen_assistant'")
    assert ran == [{"by": _uid(postgres_url, "alice@example.com"), "thread": "t-panel",
                    "run": body["runId"]}]  # its own run, for Alice, in her buddy's run


def test_from_a_screen_without_the_screen_assistant_the_buddy_answers_alone(
    per_user_client: TestClient, inbox_org: dict[str, Any], model: dict[str, Any],  # noqa: F811
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    _may_chat(c, inbox_org, model, ("ask_screen_assistant", {}), "I'll answer myself.")
    events = _events(c.post(URL, json=_from_screen("t-alone", "help"), headers=alice))
    assert not [e for e in events if e["type"] == "SUBAGENT_STARTED"]
    assert events[-1]["type"] == "RUN_FINISHED"
