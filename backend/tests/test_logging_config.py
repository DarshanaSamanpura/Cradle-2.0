"""Tests for agent.logging_config.

The autouse reset fixture lives in `conftest.py` (`_reset_hippodb_logging`),
not here — see its docstring for why a module-local fixture isn't enough.
"""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from agent import logging_config

# ── configure() — directory and file creation ───────────────────────────────


def test_configure_creates_log_directory(tmp_path: Path) -> None:
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    assert log_dir.is_dir()


def test_configure_creates_todays_log_file(tmp_path: Path) -> None:
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    assert (log_dir / f"{date.today().isoformat()}.log").exists()


def test_configure_is_idempotent(tmp_path: Path) -> None:
    """Calling configure() twice must not register duplicate handlers.

    This can't assert a literal handler count (e.g. "== 2" for file +
    console): pytest's own logging plugin (``_pytest.logging.catching_logs``)
    attaches its LogCaptureHandler directly to *any* non-propagating logger
    — which "hippodb" is, by design (see configure() below) — for the
    duration of the test, on top of whatever configure() itself adds. That
    means the absolute count seen here always includes pytest's own
    bookkeeping handlers and varies with how the suite is invoked (compare
    a solo `pytest tests/test_logging_config.py::test_configure_is_idempotent`
    run to the full-file run), even though configure() adds exactly the
    same two handlers (file + console) either way.
    Assert the real invariant instead: the handler list is byte-for-byte
    the same object list before and after the second call, i.e. the second
    call added (and removed) nothing.
    """
    logging_config.configure(log_dir=tmp_path)
    handlers_after_first_call = list(logging.getLogger("hippodb").handlers)
    logging_config.configure(log_dir=tmp_path)  # second call is a no-op
    handlers_after_second_call = list(logging.getLogger("hippodb").handlers)
    assert handlers_after_second_call == handlers_after_first_call, (
        "second configure() call changed the hippodb logger's handlers — "
        "it should be a pure no-op")


# ── configure() — logger properties ────────────────────────────────────────


def test_hippodb_root_level_is_debug(tmp_path: Path) -> None:
    logging_config.configure(log_dir=tmp_path)
    assert logging.getLogger("hippodb").level == logging.DEBUG


def test_hippodb_root_does_not_propagate(tmp_path: Path) -> None:
    logging_config.configure(log_dir=tmp_path)
    assert not logging.getLogger("hippodb").propagate


def test_sdk_memory_does_not_propagate(tmp_path: Path) -> None:
    logging_config.configure(log_dir=tmp_path)
    assert not logging.getLogger("sdk.memory").propagate


def test_memory_client_does_not_propagate(tmp_path: Path) -> None:
    logging_config.configure(log_dir=tmp_path)
    assert not logging.getLogger("memory.client").propagate


# ── SDK loggers captured to the same daily file ─────────────────────────────


def _read_log(log_dir: Path) -> str:
    log_file = log_dir / f"{date.today().isoformat()}.log"
    return log_file.read_text(encoding="utf-8")


def test_hippodb_messages_written_to_file(tmp_path: Path) -> None:
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    logging.getLogger("hippodb.memory").debug("sentinel-hippodb")
    assert "sentinel-hippodb" in _read_log(log_dir)


def test_sdk_memory_messages_written_to_file(tmp_path: Path) -> None:
    """sdk.memory logs (SDK audit trail) land in the same daily file."""
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    logging.getLogger("sdk.memory").info("→ THINK_REQ  turn=1 sentinel-sdk-memory")
    assert "sentinel-sdk-memory" in _read_log(log_dir)


def test_memory_client_messages_written_to_file(tmp_path: Path) -> None:
    """memory.client HTTP logs land in the same daily file."""
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    logging.getLogger("memory.client").debug("-> POST /fabrics/x/think sentinel-http")
    assert "sentinel-http" in _read_log(log_dir)


def test_child_logger_inherits_file_handler(tmp_path: Path) -> None:
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    logging.getLogger("hippodb.tools").warning("tool-sentinel")
    content = _read_log(log_dir)
    assert "tool-sentinel" in content
    assert "hippodb.tools" in content


# ── Arrow helpers — log_req / log_res ───────────────────────────────────────


def test_log_req_writes_arrow_and_operation(tmp_path: Path) -> None:
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    log = logging.getLogger("hippodb.memory")
    logging_config.log_req(log, "ANCHOR", "my_fabric", label="Savings Account")
    content = _read_log(log_dir)
    assert "→ ANCHOR" in content
    assert "my_fabric" in content
    assert "Savings Account" in content


def test_log_res_writes_arrow_and_operation(tmp_path: Path) -> None:
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    log = logging.getLogger("hippodb.memory")
    logging_config.log_res(log, "ANCHOR", "my_fabric", edge_type="IS_INSTANCE_OF")
    content = _read_log(log_dir)
    assert "← ANCHOR" in content
    assert "IS_INSTANCE_OF" in content


def test_log_req_pretty_prints_payload(tmp_path: Path) -> None:
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    log = logging.getLogger("hippodb.seed")
    payload = {"concepts": [{"label": "Budget", "type": "FINANCE"}]}
    logging_config.log_req(log, "SEED_LOAD", "shared", payload=payload)
    content = _read_log(log_dir)
    assert '"label": "Budget"' in content


def test_log_res_without_payload_is_compact(tmp_path: Path) -> None:
    log_dir = tmp_path / "hippodb_logs"
    logging_config.configure(log_dir=log_dir)
    log = logging.getLogger("hippodb.fabric")
    logging_config.log_res(log, "FABRIC_INIT", "shared", concepts=42)
    content = _read_log(log_dir)
    assert "← FABRIC_INIT" in content
    assert "concepts=42" in content


# ── get_logger() ─────────────────────────────────────────────────────────────


def test_get_logger_adds_prefix() -> None:
    assert logging_config.get_logger("memory").name == "hippodb.memory"


def test_get_logger_preserves_existing_prefix() -> None:
    assert logging_config.get_logger("hippodb.fabric").name == "hippodb.fabric"


def test_get_logger_with_module_dunder_name() -> None:
    assert logging_config.get_logger("agent.tools").name == "hippodb.agent.tools"


# ── reset() ──────────────────────────────────────────────────────────────────


def test_reset_removes_handlers_from_all_loggers(tmp_path: Path) -> None:
    logging_config.configure(log_dir=tmp_path)
    logging_config.reset()
    for name in ("hippodb", "sdk.memory", "memory.client"):
        assert len(logging.getLogger(name).handlers) == 0


def test_reset_allows_reconfigure(tmp_path: Path) -> None:
    logging_config.configure(log_dir=tmp_path / "first")
    logging_config.reset()
    second = tmp_path / "second"
    logging_config.configure(log_dir=second)
    assert second.is_dir()
    assert len(logging.getLogger("hippodb").handlers) == 2
