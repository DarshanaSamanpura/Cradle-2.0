"""HippoDb operation logger — configuration and helpers.

Call ``configure()`` once at application start-up (``server.py`` does this
inside ``create_app()``). After that, every HippoDb API call is automatically
captured in the daily log file.

────────────────────────────────────────────────────────────────────────────
What gets logged and where it comes from
────────────────────────────────────────────────────────────────────────────

The SDK already produces two layers of logs automatically:

  sdk.memory       Operation-level audit trail — emitted by the SDK's own
                   audit.py for every think / query / ingest / link call.
                   Already uses → / ← arrows with full pretty-printed JSON:

                       ═══ TURN_START turn=1 fabric=my_agent utterance='Hi'
                       → THINK_REQ  turn=1 fabric=my_agent about='Hi'
                       { "about": "Hi", "steps": 3, "maxResults": 10 }
                       ← THINK_RES  turn=1 fabric=my_agent paths=2
                       { "start": "Hi", "context": [...], "paths": [...] }
                       → INGEST_REQ turn=1 fabric=my_agent concepts=1
                       { "concepts": [{"label": "...", "facts": [...]}] }
                       ← INGEST_RES turn=1 fabric=my_agent concept='...'
                       { "concept": "...", "factsSet": 1, ... }
                       ═══ TURN_END   turn=1 duration_ms=842 thinks=1 ingests=1

  memory.client    HTTP-level detail — emitted by httpx event hooks for
                   every request / response to the HippoDb REST API:

                       DEBUG  → POST http://host/fabrics/x/think {...}
                       DEBUG  ← 200 http://host/fabrics/x/think (124ms, 891 bytes)
                       WARNING← 422 http://host/fabrics/x/ingest (31ms) {error body}

Our own modules log under hippodb.* (see hierarchy below). Use log_req()
and log_res() helpers to match the SDK's → / ← arrow convention so the
full log file reads as one coherent call trace.

────────────────────────────────────────────────────────────────────────────
Logger hierarchy — our own code
────────────────────────────────────────────────────────────────────────────

  hippodb               root — any un-namespaced child lands here
  hippodb.fabric        HippoDb connection + fabric initialisation
  hippodb.seed          seed loading (concepts, bridges, intents, rules)
  hippodb.memory        memory_remember, memory_think, memory_anchor
  hippodb.tools         tool registration and dispatch
  hippodb.chat          chat handler — SDK call entry/exit

Usage::

    import logging
    log = logging.getLogger("hippodb.memory")

    # follow the SDK's → / ← arrow convention:
    from agent.logging_config import log_req, log_res

    log_req(log, "REMEMBER", fabric, label=label, facts=len(facts))
    result = await client.ingest(...)
    log_res(log, "REMEMBER", fabric, concept=result.concept, facts_set=result.facts_set)

────────────────────────────────────────────────────────────────────────────
Outputs
────────────────────────────────────────────────────────────────────────────

  Console   INFO+   human-readable; for docker logs and dev terminal
  File      DEBUG+  backend/logs/hippodb_logs/YYYY-MM-DD.log
                    rotates at midnight; 30 days retained

See CLAUDE.md → Logging for the convention every contributor must follow.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
from datetime import date
from pathlib import Path
from typing import Any

_LOG_DIR = Path(__file__).resolve().parent.parent / "logs" / "hippodb_logs"

_FMT = "%(asctime)s [%(levelname)-8s] %(name)s — %(message)s"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"

_configured = False


def configure(log_dir: Path | str | None = None) -> None:
    """Wire up all HippoDb loggers into the daily rotating file.

    Idempotent — subsequent calls after the first are silent no-ops.

    Loggers configured:
      hippodb.*     our own modules (DEBUG to file, INFO to console)
      sdk.memory    SDK operation audit trail (DEBUG to file only)
      memory.client SDK HTTP-level request/response (DEBUG to file only)

    Parameters
    ----------
    log_dir:
        Override the default directory (useful in tests — pass ``tmp_path``).
        Defaults to ``backend/logs/hippodb_logs/``.
    """
    global _configured
    if _configured:
        return
    _configured = True

    target = Path(log_dir) if log_dir else _LOG_DIR
    target.mkdir(parents=True, exist_ok=True)

    # ── Shared file handler — all loggers write here ────────────────────
    log_file = target / f"{date.today().isoformat()}.log"
    file_handler = logging.handlers.TimedRotatingFileHandler(
        filename=log_file,
        when="midnight",
        backupCount=30,
        encoding="utf-8",
        utc=False,
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(_FMT, datefmt=_DATE_FMT))

    # ── Console handler — INFO and above (our namespace only) ───────────
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter(_FMT, datefmt=_DATE_FMT))

    # ── hippodb.* — our own modules ──────────────────────────────────────
    hippodb_root = logging.getLogger("hippodb")
    hippodb_root.setLevel(logging.DEBUG)
    hippodb_root.propagate = False
    hippodb_root.addHandler(file_handler)
    hippodb_root.addHandler(console_handler)

    # ── sdk.memory — SDK operation audit trail (→/← arrows + JSON) ──────
    # Already emits beautifully formatted turn/request/response blocks.
    # We capture it to the same daily file so the full call trace is there.
    sdk_memory = logging.getLogger("sdk.memory")
    sdk_memory.setLevel(logging.DEBUG)
    sdk_memory.propagate = False   # stop it reaching the root Python logger
    sdk_memory.addHandler(file_handler)

    # ── memory.client — SDK HTTP-level request/response ──────────────────
    # Logs "→ METHOD URL body" / "← STATUS URL Xms bytes" per httpx call.
    mem_client = logging.getLogger("memory.client")
    mem_client.setLevel(logging.DEBUG)
    mem_client.propagate = False
    mem_client.addHandler(file_handler)

    # ── sdk.agent — full chat turn frame ─────────────────────────────────
    # Emits ╔══ CHAT TURN N ══, LLM rounds, tool calls, and
    # ╚══ CHAT TURN N COMPLETE with timing. Without this the daily log has
    # memory operations but no surrounding chat context.
    sdk_agent = logging.getLogger("sdk.agent")
    sdk_agent.setLevel(logging.DEBUG)
    sdk_agent.propagate = False
    sdk_agent.addHandler(file_handler)
    sdk_agent.addHandler(console_handler)

    # ── sdk.runner — startup events ───────────────────────────────────────
    # Logs fabric creation, seed load, tool registration — the events that
    # precede the first CHAT TURN in the daily file.
    sdk_runner = logging.getLogger("sdk.runner")
    sdk_runner.setLevel(logging.DEBUG)
    sdk_runner.propagate = False
    sdk_runner.addHandler(file_handler)
    sdk_runner.addHandler(console_handler)

    # ── sdk.llm — per-call model + token usage ────────────────────────────
    # Logs "LLM <provider/model>: N in / N out, stop=..., tools=N" for every
    # LLM call. Captures provider and model name so multi-model routing is
    # visible in the log trace.
    sdk_llm = logging.getLogger("sdk.llm")
    sdk_llm.setLevel(logging.DEBUG)
    sdk_llm.propagate = False
    sdk_llm.addHandler(file_handler)
    sdk_llm.addHandler(console_handler)

    # ── Silence noisy libraries that propagate to root ───────────────────
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


# ─── Arrow helpers — use in your own modules ────────────────────────────────
# Follow the same format as sdk.memory so the log file reads as one
# coherent call trace rather than two different styles side by side.

def log_req(
    logger: logging.Logger,
    operation: str,
    fabric: str,
    payload: dict[str, Any] | None = None,
    **summary: Any,
) -> None:
    """Log an outgoing HippoDb call with a → arrow.

    Mirrors the SDK's own audit format::

        → OPERATION  turn=? fabric=<fabric> key=val ...
        { "key": "val", ... }

    Parameters
    ----------
    logger:   the caller's ``hippodb.*`` logger
    operation: short UPPER_CASE name, e.g. ``"SEED_LOAD"``, ``"ANCHOR"``
    fabric:   fabric name (from client.fabric or fabric.resolve_fabric_name())
    payload:  full dict to pretty-print as JSON below the header line
    **summary: key=val pairs shown inline on the header line (no PII)

    Example::

        log_req(log, "ANCHOR", fabric, payload={"from": label, "to": seed},
                from_label=label, seed=seed, edge_type=edge_type)
    """
    summary_str = "  ".join(f"{k}={v!r}" for k, v in summary.items())
    header = f"→ {operation:<12} fabric={fabric}  {summary_str}".rstrip()
    if payload:
        body = _pretty(payload)
        logger.debug("%s\n%s", header, body)
    else:
        logger.debug("%s", header)


def log_res(
    logger: logging.Logger,
    operation: str,
    fabric: str,
    payload: dict[str, Any] | None = None,
    **summary: Any,
) -> None:
    """Log a HippoDb response with a ← arrow.

    Mirrors the SDK's own audit format::

        ← OPERATION  turn=? fabric=<fabric> key=val ...
        { "key": "val", ... }

    Parameters
    ----------
    logger:   the caller's ``hippodb.*`` logger
    operation: same UPPER_CASE name used in the matching ``log_req`` call
    fabric:   fabric name
    payload:  full response dict to pretty-print (omit for compact responses)
    **summary: result summary fields shown inline (counts, status flags)

    Example::

        log_res(log, "ANCHOR", fabric, edge_type=result.get("edgeType"))
    """
    summary_str = "  ".join(f"{k}={v!r}" for k, v in summary.items())
    header = f"← {operation:<12} fabric={fabric}  {summary_str}".rstrip()
    if payload:
        body = _pretty(payload)
        logger.debug("%s\n%s", header, body)
    else:
        logger.debug("%s", header)


def get_logger(name: str) -> logging.Logger:
    """Return a ``hippodb.*`` logger, adding the prefix when absent.

    Usage::

        from agent.logging_config import get_logger
        log = get_logger("memory")      # → hippodb.memory
        log = get_logger(__name__)      # → hippodb.agent.my_module

    Prefer ``logging.getLogger("hippodb.<module>")`` directly in most
    modules; use this helper only when the caller already imports from here.
    """
    if not name.startswith("hippodb"):
        name = f"hippodb.{name}"
    return logging.getLogger(name)


def reset() -> None:
    """Remove all handlers from configured loggers and reset the flag.

    **For tests only.** Call in a teardown fixture to isolate test runs.

    Also restores ``propagate`` to its pre-``configure()`` default (``True``).
    Leaving it ``False`` after a reset is an incomplete undo: pytest's own
    logging plugin attaches its capture handler directly onto any
    *non-propagating* logger it finds at the start of every setup/call/
    teardown phase (see ``_pytest.logging.catching_logs`` — it has to, since
    a non-propagating logger's records never reach the root handler pytest
    normally captures from). ``agent/server.py``'s module-level ``app =
    create_app()`` (needed for ``uvicorn agent.server:app``) calls
    ``configure()`` for real the moment the module is imported — often
    during test collection, before any test's own fixtures run — which
    would otherwise leave every ``hippodb.*`` logger permanently
    non-propagating for the rest of the session, and pytest's own handlers
    would keep reappearing on them every phase no matter how thoroughly a
    per-test fixture clears the handler list.
    """
    global _configured
    for name in ("hippodb", "sdk.memory", "memory.client", "sdk.agent", "sdk.runner", "sdk.llm"):
        logger = logging.getLogger(name)
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()
        logger.propagate = True
    _configured = False


# ─── Internal ────────────────────────────────────────────────────────────────

def _pretty(d: Any) -> str:
    try:
        return json.dumps(d, indent=2, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as exc:
        return f"<unserializable: {exc!r}>"
