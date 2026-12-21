"""Installing the reference runtime at startup — never over a project's own piece.

DERIVED FROM docs/reference/AGENT-RUNTIME.md and CRADLE-DECISIONS.md #45, #46.

Called once in per-user mode, after the seat runtime starts. Each of the three
installable plug-in points — seat handler, setup assistant, approval classifier
— gets Cradle's reference only if nothing is installed there yet, so a project
that installs its own at import keeps it. Chat is chosen in ``make_handler``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from agent import approval_classifier, setup_assistant
from agent.seats import runtime as seat_runtime
from agent.settings import Settings

log = logging.getLogger(__name__)


def install_reference(settings: Settings) -> Callable[[], None]:
    """Install what the project left empty; return what undoes exactly that."""
    if not settings.has_llm_config:
        log.info("agent runtime off: no LLM provider key — agent seats do not run, no "
                 "setup assistant, approval by buttons only")
        return lambda: None
    try:
        from agent.runtime.assistants import LlmApprovalClassifier, LlmSetupAssistant
        from agent.runtime.seat_handler import ReferenceSeatHandler
    except ImportError:
        log.warning("agent runtime off: hippodb-agent-sdk is not importable")
        return lambda: None

    undo: list[Callable[[], None]] = []
    installed: list[str] = []
    if seat_runtime.installed() is None:
        seat_runtime.install_handler(ReferenceSeatHandler(settings))
        undo.append(lambda: seat_runtime.install_handler(None))
        installed.append("seat handler")
    if not setup_assistant.installed():
        setup_assistant.install(LlmSetupAssistant(settings))
        undo.append(lambda: setup_assistant.install(None))
        installed.append("setup assistant")
    if not approval_classifier.installed():
        approval_classifier.install(LlmApprovalClassifier(settings))
        undo.append(lambda: approval_classifier.install(None))
        installed.append("approval classifier")
    log.info("agent runtime: reference %s", ", ".join(installed) or "— none, all the project's")

    def uninstall() -> None:
        for step in undo:
            step()

    return uninstall
