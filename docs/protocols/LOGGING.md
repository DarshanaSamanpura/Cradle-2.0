# HippoDb Operation Logging

Every module that performs a HippoDb operation **must** obtain a named
`hippodb.*` logger and use the `→`/`←` arrow helpers. This is a mandatory
measurement — it makes every SDK call auditable in one coherent daily log file.

---

## Log file location

```
backend/logs/hippodb_logs/YYYY-MM-DD.log
```

- Rotates at midnight, 30 days retained.
- All layers (startup, chat turns, memory operations, HTTP calls) write to the
  **same** daily file so a single tail or grep covers the full picture.
- Created automatically on first `make dev` — no manual setup needed.

---

## What the log file captures — layer by layer

Six logger families write to the daily file. Reading top-down gives a complete
trace from server start to end of each chat turn.

### `sdk.runner` — startup

Emitted once when the agent boots, before any user connects:

```
[INFO] sdk.runner — Created fabric 'my_agent'
[INFO] sdk.runner — Pre-education loaded: {"concepts": 12, "bridges": 8}
[INFO] sdk.runner — Semantic index built: 12 concepts indexed
[INFO] sdk.runner — Infrastructure ready — 5 tools available
```

### `sdk.agent` — chat turn frame

The outer frame for every conversation turn. Shows which tools were discovered,
every LLM round, every tool call and its result, and a final completion line
with timing. Nothing in the memory layers makes sense without this context:

```
[INFO] sdk.agent — ╔══ CHAT TURN 1 ══════════════════════════════════
[INFO] sdk.agent — ║ User message: What's my budget?
[INFO] sdk.agent — ║ Discovery: 3 tools selected
[INFO] sdk.agent — ╠── LLM ROUND 1/10 ─────────────────────────────
[INFO] sdk.agent — ║ LLM response in 612ms | stop_reason=tool_use | usage: in=1340 out=45
[INFO] sdk.agent — ║ LLM TOOL_USE: memory_think({"about": "budget"})
[INFO] sdk.agent — ╠── TOOL EXEC: memory_think ─────────────────────
[INFO] sdk.agent — ║ Result: 2048 chars in 121ms
[INFO] sdk.agent — ╠── LLM ROUND 2/10 ─────────────────────────────
[INFO] sdk.agent — ║ LLM TEXT: Your budget this month is...
[INFO] sdk.agent — ╠── FINAL RESPONSE (112 chars, 2 rounds) ────────
[INFO] sdk.agent — ╚══ CHAT TURN 1 COMPLETE ═══════════════════════
```

### `sdk.memory` — operation audit trail

Turn-correlated record of every think/query/ingest/link call. Emitted
automatically by the SDK's `audit.py` — no extra code needed:

```
[INFO] sdk.memory — ═══ TURN_START turn=1 fabric=my_agent utterance='What's my budget?'
[INFO] sdk.memory — → THINK_REQ  turn=1 fabric=my_agent about='budget' steps=3
                    { "about": "budget", "steps": 3, "maxResults": 10 }
[INFO] sdk.memory — ← THINK_RES  turn=1 fabric=my_agent paths=3
                    { "start": "budget", "context": [...], "paths": [...] }
[INFO] sdk.memory — ═══ TURN_END turn=1 duration_ms=1102 thinks=1 queries=0 ingests=0 links=0
```

### `memory.client` — HTTP layer

Raw HTTP request/response for every call to the HippoDb REST API. Verbose —
useful for diagnosing timeouts or unexpected status codes:

```
[DEBUG] memory.client — → POST http://localhost:7700/fabrics/my_agent/think {...}
[DEBUG] memory.client — ← 200 http://localhost:7700/fabrics/my_agent/think (118ms, 2.1kb)
[WARNING] memory.client — ← 422 http://localhost:7700/fabrics/my_agent/ingest (31ms) {error}
```

### `hippodb.*` — your own modules

Custom module logs using `log_req`/`log_res`. See the section below for how
to add these to any module that calls HippoClient:

```
[DEBUG] hippodb.memory — → LINK  fabric=my_agent  from_label='Budget'  to_label='FINANCE'  edge_type='IS_A'
[DEBUG] hippodb.memory — ← LINK  fabric=my_agent  edge_status='CONSOLIDATED'  weight=0.8
```

---

## What you must add — logging around your own HippoDb wrappers

```python
import logging
from agent.logging_config import log_req, log_res

log = logging.getLogger("hippodb.memory")   # use your module's namespace

# Before the SDK call — outgoing arrow:
log_req(log, "ANCHOR", fabric, payload={"from": label, "to": seed},
        from_label=label, seed=seed, edge_type=edge_type)

result = await client.link(label, seed, edge_type=edge_type)

# After the SDK call — response arrow:
log_res(log, "ANCHOR", fabric, edge_type=result.get("edgeType"))
```

This produces in the log file:
```
→ ANCHOR       fabric=my_agent  from_label='Budget'  seed='FINANCE'  edge_type='IS_INSTANCE_OF'
{ "from": "Budget", "to": "FINANCE", "edge_type": "IS_INSTANCE_OF" }
← ANCHOR       fabric=my_agent  edge_type='IS_INSTANCE_OF'
```

---

## Logger namespace per module

| Module | Logger name |
|--------|-------------|
| `fabric.py` | `hippodb.fabric` |
| `seed/` | `hippodb.seed` |
| `memory_anchor.py` | `hippodb.memory` |
| `tools.py` | `hippodb.tools` |
| `chat.py` | `hippodb.chat` |

---

## Level rules

| Event | Level |
|-------|-------|
| Startup / fabric init / seed load | `INFO` |
| Chat turn open / close | `INFO` |
| Tool selected / executed | `INFO` |
| SDK call (wrap + result) | `DEBUG` via `log_req` / `log_res` |
| Memory conflict detected | `WARNING` |
| SDK call failure | `ERROR` + `log.exception("…")` |

---

## Hard rules

- Never log raw message content — structural metadata only (labels, counts,
  IDs, operation names). Message content is private.
- Use `log.exception("…")` inside `except` blocks — appends the traceback automatically.
- Never call `logging.basicConfig()` — it conflicts with the configured handlers.
- Log directory: `backend/logs/hippodb_logs/YYYY-MM-DD.log` (daily rotation,
  30 days retained). See `backend/agent/logging_config.py` for the full config.
