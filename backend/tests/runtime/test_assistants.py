"""The reference setup assistant and approval classifier, on a scripted LLM."""

from __future__ import annotations

from typing import Any

import pytest

from agent.runtime import assistants
from agent.runtime.assistants import LlmApprovalClassifier, LlmSetupAssistant
from agent.settings import Settings
from agent.setup_assistant import SetupContext, Turn
from tests.runtime.fakes import ScriptedLlm

_CONTEXT = SetupContext(
    seat_id="seat-1", title="AP Chasing", reports_to="AP Accountant",
    delegated={"example_supplier_message:send": {"limit": None, "preauthorized": False}},
    subscriptions=[], budgets=[], deadline_hours=48,
    delegable=["example_invoice:read"], subscribable=["example_invoice.ingest.succeeded"], piles=[],
    capabilities={"example_supplier_message:send": {"risk": "external"}, "example_invoice:read": {"risk": "read"}},
)


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    box: dict[str, Any] = {"llm": ScriptedLlm(), "models": []}

    def fake_build_llm(_settings: Settings, model: str = "") -> Any:
        box["models"].append(model)
        return box["llm"]

    monkeypatch.setattr(assistants, "build_llm", fake_build_llm)
    return box


# ── Setup assistant ─────────────────────────────────────────────────


def test_the_assistant_answers_with_one_proposal_from_the_reply_tool(
    llm: dict[str, Any],
) -> None:
    llm["llm"] = ScriptedLlm(("reply", {
        "text": "I can let it read invoices.",
        "suggestions": ["Yes", "No", "What else?", "Later", "Too many"],
        "proposal": {"kind": "delegate", "capabilities": ["example_invoice:read"]},
    }))
    assistant = LlmSetupAssistant(Settings(setup_assistant_model="anthropic/claude-sonnet-5-5"))

    reply = assistant(_CONTEXT, [Turn("person", "It should check invoices too")])

    assert reply.text == "I can let it read invoices."
    assert reply.proposal == {"kind": "delegate", "capabilities": ["example_invoice:read"]}
    assert list(reply.suggestions) == ["Yes", "No", "What else?", "Later"]  # at most four
    assert llm["models"] == ["anthropic/claude-sonnet-5-5"]
    assert llm["llm"].seen_tools == [["reply"]]


def test_the_assistant_is_told_exactly_what_it_may_propose_from(llm: dict[str, Any]) -> None:
    llm["llm"] = ScriptedLlm(("reply", {"text": "ok"}))
    LlmSetupAssistant(Settings())(_CONTEXT, [Turn("person", "hi")])
    system = llm["llm"].seen_systems[0]
    for fact in ("AP Chasing", "AP Accountant", "example_invoice:read", "example_invoice.ingest.succeeded",
                 "example_supplier_message:send", "\"risk\": \"external\""):
        assert fact in system
    assert "never change anything yourself" in system


def test_the_assistant_is_told_what_was_accepted_and_not_to_offer_it_again(
    llm: dict[str, Any],
) -> None:
    import dataclasses

    llm["llm"] = ScriptedLlm(("reply", {"text": "ok"}))
    accepted = {"kind": "delegate", "capabilities": ["example_invoice:read"]}
    LlmSetupAssistant(Settings())(dataclasses.replace(_CONTEXT, pending=(accepted,)),
                                  [Turn("person", "what next?")])
    system = llm["llm"].seen_systems[0]
    assert '"accepted_not_yet_applied": [' in system and "never propose one of them again" in system


def test_a_conversation_the_assistant_started_still_opens_with_the_person(
    llm: dict[str, Any],
) -> None:
    llm["llm"] = ScriptedLlm(("reply", {"text": "ok"}))
    LlmSetupAssistant(Settings())(_CONTEXT, [Turn("assistant", "What should it do?"),
                                             Turn("person", "Chase suppliers")])
    roles = [m["role"] for m in llm["llm"].seen_messages[0]]
    assert roles == ["user", "assistant", "user"]


def test_plain_text_without_the_tool_is_a_reply_with_no_proposal(llm: dict[str, Any]) -> None:
    llm["llm"] = ScriptedLlm("Tell me more about the job.")
    reply = LlmSetupAssistant(Settings())(_CONTEXT, [Turn("person", "hi")])
    assert reply.text == "Tell me more about the job." and reply.proposal is None


def test_a_proposal_without_a_kind_is_dropped(llm: dict[str, Any]) -> None:
    llm["llm"] = ScriptedLlm(("reply", {"text": "Here.", "proposal": {"capabilities": ["x"]}}))
    assert LlmSetupAssistant(Settings())(_CONTEXT, [Turn("person", "hi")]).proposal is None


# ── Approval classifier ─────────────────────────────────────────────


@pytest.mark.parametrize("verdict", ["approve", "reject", "neither"])
def test_the_classifier_returns_the_models_verdict(llm: dict[str, Any], verdict: str) -> None:
    llm["llm"] = ScriptedLlm(("verdict", {"verdict": verdict}))
    assert LlmApprovalClassifier(Settings())("oui, payez") == verdict


def test_the_classifier_sees_the_persons_message_and_nothing_else(llm: dict[str, Any]) -> None:
    llm["llm"] = ScriptedLlm(("verdict", {"verdict": "approve"}))
    LlmApprovalClassifier(Settings(approval_classifier_model="anthropic/claude-haiku-4-5"))(
        "ok, pay it")
    assert llm["llm"].seen_messages == [[{"role": "user", "content": "ok, pay it"}]]
    assert llm["models"] == ["anthropic/claude-haiku-4-5"]
    assert "When in doubt, it is neither." in llm["llm"].seen_systems[0]


@pytest.mark.parametrize("step", ["Sure!", ("verdict", {"verdict": "maybe"}), ("other", {})])
def test_anything_but_a_clear_verdict_is_neither(llm: dict[str, Any], step: Any) -> None:
    llm["llm"] = ScriptedLlm(step)
    assert LlmApprovalClassifier(Settings())("hmm") == "neither"
