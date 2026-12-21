"""Which model answers: routing or one model, from settings alone."""

from __future__ import annotations

import json
import os

import litellm
import pytest
from hippodb_agent.core.llm import LlmClient, ModelRouter

from agent.runtime.llm import build_llm, export_provider_keys
from agent.settings import Settings

_ROUTES = json.dumps({"anthropic/claude-opus-5-5": "hard", "anthropic/claude-haiku-4-5": "easy"})


def test_one_model_by_default() -> None:
    llm = build_llm(Settings(model="anthropic/claude-opus-5-5"))
    assert isinstance(llm, LlmClient)
    assert llm.model == "anthropic/claude-opus-5-5"


def test_routing_when_both_routing_settings_are_set() -> None:
    llm = build_llm(Settings(llm_routing_models=_ROUTES,
                             llm_router_model="anthropic/claude-haiku-4-5"))
    assert isinstance(llm, ModelRouter)
    assert llm.router_model == "anthropic/claude-haiku-4-5"


def test_a_parts_own_model_wins_over_routing() -> None:
    llm = build_llm(Settings(llm_routing_models=_ROUTES, llm_router_model="r"),
                    model="anthropic/claude-sonnet-5-5")
    assert isinstance(llm, LlmClient)
    assert llm.model == "anthropic/claude-sonnet-5-5"


def test_one_llm_round_is_bounded() -> None:
    build_llm(Settings(llm_call_timeout_s=33))
    assert litellm.request_timeout == 33


def test_provider_keys_reach_litellm_without_overriding_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # setenv (not delenv) so teardown removes what export_provider_keys writes;
    # a leaked key would turn every later test's Settings() into an LLM config.
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-the-environment")
    export_provider_keys(Settings(openai_api_key="from-dotenv", anthropic_api_key="ignored"))
    assert os.environ["OPENAI_API_KEY"] == "from-dotenv"
    assert os.environ["ANTHROPIC_API_KEY"] == "from-the-environment"
