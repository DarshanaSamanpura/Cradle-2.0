"""The reference setup assistant and approval classifier behind their real endpoints.

Real app, database and guards; only the LLM is scripted. What these prove is the
wiring: the reference assistant's proposal goes through the same check as any
assistant's, and the reference classifier's verdict decides an item exactly as
the seam allows — the person's own message, about the version they saw.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent import approval_classifier, setup_assistant
from agent.runtime import assistants
from agent.runtime.assistants import LlmApprovalClassifier, LlmSetupAssistant
from agent.settings import Settings
from tests.routes.test_inbox_messages import _item, _release
from tests.routes.test_inbox_messages import _say as _say_in_item
from tests.routes.test_setup_assistant import _say
from tests.runtime.fakes import ScriptedLlm


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    box: dict[str, Any] = {"llm": ScriptedLlm()}
    monkeypatch.setattr(assistants, "build_llm", lambda _s, model="": box["llm"])
    yield box
    setup_assistant.install(None)
    approval_classifier.install(None)


def test_the_reference_assistants_proposal_is_checked_like_any_other(
    per_user_client: TestClient, inbox_org: dict[str, Any], llm: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]["id"]
    llm["llm"] = ScriptedLlm(
        ("reply", {"text": "It can read invoices.",
                   "proposal": {"kind": "delegate", "capabilities": ["example_invoice:read"]}}),
        ("reply", {"text": "And run payroll.",
                   "proposal": {"kind": "delegate", "capabilities": ["payroll:run"]}}))
    setup_assistant.install(LlmSetupAssistant(Settings()))  # takes its LLM when built
    assert c.get("/api/org/setup-assistant", headers=alice).json() == {"installed": True}
    offered = _say(c, alice, seat, "it should read invoices").json()
    assert offered["proposal"] == {"kind": "delegate", "capabilities": ["example_invoice:read"]}

    refused = _say(c, alice, seat, "and payroll").json()
    assert refused["proposal"] is None
    assert refused["text"].startswith("I can't offer that change")


def test_the_reference_classifier_approves_by_message(
    per_user_client: TestClient, inbox_org: dict[str, Any], llm: dict[str, Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    llm["llm"] = ScriptedLlm(("verdict", {"verdict": "approve"}))
    approval_classifier.install(LlmApprovalClassifier(Settings()))  # takes its LLM when built
    item = _release(inbox_org)

    said = _say_in_item(c, alice, item, "oui, payez", 1).json()

    assert (said["verdict"], said["state"]) == ("approve", "approved")
    assert _item(c, alice, item)["executions"]
    assert llm["llm"].seen_messages == [[{"role": "user", "content": "oui, payez"}]]
