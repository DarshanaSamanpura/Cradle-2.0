# LLM Routing — Cradle integration guide

Cradle agents support two LLM modes: **single-model** (default) and **multi-model
routing** (opt-in via `.env`). Switching between them is a **`.env`-only change**
— no code edits required — because Cradle's reference runtime
(`backend/agent/runtime/llm.py:build_llm`) uses the canonical if/else pattern
described below. A replacement handler must keep it.

---

## The canonical wiring pattern

**Wire this once, on your first SDK integration.** It handles both modes
automatically — no revisiting when you switch from single to routing later.

As in `backend/agent/runtime/llm.py → build_llm` (which returns the `llm` the
agent is built with):

```python
import json
from hippodb_agent.core.llm import ModelRouter

if settings.llm_routing_models and settings.llm_router_model:
    routing_map = json.loads(settings.llm_routing_models)
    llm = ModelRouter(routing_models=routing_map, router_model=settings.llm_router_model)
    agent = BaseAgent(role=role, registry=registry, llm=llm)
else:
    agent = BaseAgent(role=role, registry=registry, model=settings.model)
```

With this in place:
- **Single-model mode** — omit `LLM_ROUTING_MODELS` and `LLM_ROUTER_MODEL` from
  `.env`. The `else` branch runs; `MODEL` is used directly.
- **Routing mode** — set `LLM_ROUTING_MODELS` and `LLM_ROUTER_MODEL` in `.env`.
  The `if` branch runs; `ModelRouter` handles every turn. No code change needed.

> **Why not just `model=settings.model`?** `BaseAgent` has no way to detect routing
> intent from environment variables — it only routes when handed a `ModelRouter`
> object via `llm=`. Writing `model=settings.model` alone and then setting
> `LLM_ROUTING_MODELS` in `.env` produces no error; routing is silently ignored.
> `make audit` Task 6 catches this misconfiguration.

---

## `.env` configuration

### Single-model (default)

```env
MODEL=anthropic/claude-opus-5-5
ANTHROPIC_API_KEY=sk-ant-...
```

Any LiteLLM-supported provider works — swap the model string and set its key:

```env
MODEL=openai/gpt-4o
OPENAI_API_KEY=sk-...
```

### Multi-model routing

```env
# Map of model → what it handles best (free-text, read by the router LLM)
LLM_ROUTING_MODELS={"anthropic/claude-opus-5-5": "complex reasoning and deep analysis", "anthropic/claude-sonnet-5-5": "everyday questions and drafting", "anthropic/claude-haiku-4-5": "quick classifications and summaries"}

# Cheap model that makes the routing decision each turn
LLM_ROUTER_MODEL=anthropic/claude-haiku-4-5

# Provider keys for every model declared above
ANTHROPIC_API_KEY=sk-ant-...
```

With the canonical wiring pattern in place, this is the only change needed to
enable routing.

---

## How routing works at runtime

1. A user message arrives.
2. The router model reads the message and the model→task map, then selects the
   best model for this turn.
3. The selected model handles the full turn including all tool-call rounds.
4. The next turn makes a fresh routing decision.

The routing decision is one LLM call (cheap model, 64 output tokens max) made
once per turn before any tool use.

---

## Fallback behaviour

| Situation | What happens |
|-----------|-------------|
| `LLM_ROUTING_MODELS` set, `LLM_ROUTER_MODEL` missing | SDK falls back to single-model using `MODEL`. `make audit` flags this. |
| `LLM_ROUTER_MODEL` set, `LLM_ROUTING_MODELS` empty | SDK raises `RuntimeError` at startup. `make audit` flags this. |
| Router selects an unknown model | Falls back to the first model in the routing map. |
| Router call fails (network, auth) | Falls back to the first model in the routing map, logs a warning. |
| Provider key missing for a routed model | LiteLLM raises `AuthenticationError` at call time. No silent fallback. |

---

## `make audit` checks

Two automated checks cover LLM config. Both run on every `make audit` invocation.

**Routing key coverage** — verifies that every provider referenced in
`LLM_ROUTING_MODELS` (and `LLM_ROUTER_MODEL`) has its API key present in `.env`.
Catches missing keys before they cause a runtime `AuthenticationError`.

**Task 6 — routing wired** — verifies that when routing vars are set AND the SDK
is wired, `ModelRouter` is passed as `llm=` to `BaseAgent`. Catches the silent
"routing configured but ignored" failure.

---

## Provider API key reference

| Provider | Variable |
|----------|----------|
| Anthropic | `ANTHROPIC_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| xAI (Grok) | `XAI_API_KEY` |
| Google / Gemini | `GOOGLE_API_KEY` or `GEMINI_API_KEY` |
| Cohere | `COHERE_API_KEY` |
| Mistral | `MISTRAL_API_KEY` |
| Ollama (local) | *(no key needed)* |

---

## Full `.env` example

```env
# ── Single LLM (default) ──────────────────────────────
MODEL=anthropic/claude-opus-5-5
ANTHROPIC_API_KEY=sk-ant-...

# ── Multi-LLM routing (uncomment to enable) ───────────
# LLM_ROUTING_MODELS={"anthropic/claude-opus-5-5": "complex reasoning and deep analysis", "anthropic/claude-haiku-4-5": "simple questions and lightweight tasks"}
# LLM_ROUTER_MODEL=anthropic/claude-haiku-4-5

# ── Additional provider keys (routing or single-LLM) ──
# OPENAI_API_KEY=sk-...
# XAI_API_KEY=...
# GOOGLE_API_KEY=...
# GEMINI_API_KEY=...
# COHERE_API_KEY=...
# MISTRAL_API_KEY=...

# ── HippoDb ───────────────────────────────────────────
HIPPODB_URL=http://localhost:7700
```
