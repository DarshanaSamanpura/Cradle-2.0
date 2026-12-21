"""Drafting an agent seat's memory instructions — Suggest, and a proposal in the
setup conversation (CRADLE-DECISIONS.md #106). The setup assistant drafts; nothing
is saved until a person saves it; links go only to the project's anchor kinds.

The fixture AP chart: Alice manages agent seats beneath her AP Accountant seat;
Bob manages none of them."""

# ruff: noqa: F811 — the fixtures imported below are the test arguments

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent import setup_assistant
from agent.seed.anchors import SeedAnchor
from agent.services.agent_seats.memory import DRAFT_ASK
from agent.setup_assistant import Reply
from tests.routes.test_agent_seat_routes import _agent
from tests.routes.test_setup_assistant import Scripted, _proposal, assistant  # noqa: F401

DRAFT = {"kind": "memory", "remember": " A vehicle's repeat complaints. ",
         "never_remember": "Prices, amounts or stock.",
         "link_to": "The vehicle, by registration.", "look_first": "Recall the vehicle first.",
         "links": ["vehicle"], "missing": ["invoice", "vehicle"]}
PARTS = {"remember": "A vehicle's repeat complaints.", "never_remember": "Prices, amounts or stock.",
         "link_to": "The vehicle, by registration.", "look_first": "Recall the vehicle first."}


@pytest.fixture
def anchors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("agent.services.agent_seats.setup.ANCHORS",
                        [SeedAnchor(trigger="a specific vehicle", to="vehicle")])


def _suggest(c: TestClient, auth: dict[str, str], seat: str) -> Any:
    return c.post(f"/api/org/agents/{seat}/memory/draft", headers=auth)


def test_suggest_returns_a_draft_and_saves_nothing(
    per_user_client: TestClient, org: dict[str, Any], assistant: Scripted,  # noqa: F811
    anchors: None,
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "Intake")
    assistant.replies[DRAFT_ASK] = Reply("Here is a draft.", (), DRAFT)
    drafted = _suggest(c, alice, seat["id"])
    assert drafted.status_code == 200, drafted.text
    assert drafted.json() == {"id": seat["id"], "text": "Here is a draft.", "draft": {
        **PARTS, "links": ["vehicle"], "missing": ["invoice"]}}  # a declared kind isn't missing
    assert c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()["memory"] is None

    context = assistant.seen[-1][0]  # what it drafted from
    assert context.memory is None and context.anchors == ({"kind": "vehicle",
                                                           "trigger": "a specific vehicle"},)
    assert context.open_loops and isinstance(context.gap_topics, tuple)


def test_an_invented_kind_is_refused_and_the_same_text_is_not_offered(
    per_user_client: TestClient, org: dict[str, Any], assistant: Scripted,  # noqa: F811
    anchors: None,
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "Intake")
    assistant.replies[DRAFT_ASK] = Reply("Draft.", (), {**DRAFT, "links": ["invoice"]})
    refused = _suggest(c, alice, seat["id"]).json()
    assert refused["draft"] is None and "invoice is not a kind" in refused["text"]

    c.put(f"/api/org/agents/{seat['id']}/memory", json=PARTS, headers=alice)
    assistant.replies[DRAFT_ASK] = Reply("Draft.", (), DRAFT)
    same = _suggest(c, alice, seat["id"]).json()
    assert same["draft"] is None and "already" in same["text"]
    assert assistant.seen[-1][0].memory == PARTS

    assistant.replies[DRAFT_ASK] = Reply("I need to know its job first.")
    assert _suggest(c, alice, seat["id"]).json() == {
        "id": seat["id"], "draft": None, "text": "I need to know its job first."}


def test_suggest_is_for_its_manager_and_needs_an_assistant(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice, bob = per_user_client, org["people"]["alice"], org["people"]["bob"]
    seat = _agent(c, alice, "Intake")
    none = _suggest(c, alice, seat["id"])
    assert none.status_code == 409 and "by hand" in none.text
    setup_assistant.install(Scripted())
    try:
        assert _suggest(c, bob, seat["id"]).status_code == 403
    finally:
        setup_assistant.install(None)


def test_the_setup_conversation_offers_it_and_applies_nothing(
    per_user_client: TestClient, inbox_org: dict[str, Any], assistant: Scripted,  # noqa: F811
    anchors: None,  # the kinds are this test's, whatever a project declares
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]["id"]
    body = _proposal(c, alice, seat, assistant, {**DRAFT, "links": [], "missing": ["invoice"]})
    assert body["proposal"] == {"kind": "memory", **PARTS, "links": [], "missing": ["invoice"]}
    assert c.get(f"/api/org/agents/{seat}", headers=alice).json()["memory"] is None
    empty = _proposal(c, alice, seat, assistant, {"kind": "memory", "remember": " "})
    assert empty["proposal"] is None and "at least one" in empty["text"]
    long = _proposal(c, alice, seat, assistant, {"kind": "memory", "remember": "x" * 2001})
    assert long["proposal"] is None and "2000" in long["text"]
