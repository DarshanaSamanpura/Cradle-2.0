"""Which model answers — single model or routing, from settings alone.

DERIVED FROM AGENT.md §7 → Models and docs/protocols/LLM-ROUTING.md.

Switching from one model to routing is a ``.env`` change with no code edit:
when ``LLM_ROUTING_MODELS`` and ``LLM_ROUTER_MODEL`` are both set, every
part of the runtime without its own model setting routes; a part with its
own setting (``SEAT_MODEL``) uses exactly that model.
"""

from __future__ import annotations

import json
import os
from typing import Any

from agent.settings import Settings

_PROVIDER_KEYS = {
    "ANTHROPIC_API_KEY": "anthropic_api_key",
    "OPENAI_API_KEY": "openai_api_key",
    "XAI_API_KEY": "xai_api_key",
    "GOOGLE_API_KEY": "google_api_key",
    "GEMINI_API_KEY": "gemini_api_key",
    "COHERE_API_KEY": "cohere_api_key",
    "MISTRAL_API_KEY": "mistral_api_key",
}


def export_provider_keys(settings: Settings) -> None:
    """LiteLLM reads provider keys from the environment; .env values reach it here.
    A key already in the environment wins, as it does for every other setting."""
    for env_var, field in _PROVIDER_KEYS.items():
        value = getattr(settings, field)
        if value and not os.environ.get(env_var):
            os.environ[env_var] = value


def build_llm(settings: Settings, model: str = "") -> Any:
    """The LLM client for one part of the runtime.

    ``model`` is that part's own setting; empty means "the agent's default",
    which is routing when configured and ``MODEL`` otherwise.
    """
    import litellm
    from hippodb_agent.core.llm import LlmClient, ModelRouter

    export_provider_keys(settings)
    # Bounds one LLM round; asyncio.wait_for around the whole turn bounds the rest.
    litellm.request_timeout = settings.llm_call_timeout_s
    timeout = settings.llm_call_timeout_s
    if not model and settings.llm_routing_models and settings.llm_router_model:
        routing_map = json.loads(settings.llm_routing_models)
        llm = ModelRouter(routing_models=routing_map, router_model=settings.llm_router_model,
                          timeout=timeout)
        return llm
    return LlmClient(model=model or settings.model, timeout=timeout)
