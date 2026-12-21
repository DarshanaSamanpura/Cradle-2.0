"""Which reference pieces startup installs — never over a project's own."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from agent import approval_classifier, setup_assistant
from agent.runtime.assistants import LlmApprovalClassifier, LlmSetupAssistant
from agent.runtime.install import install_reference
from agent.runtime.seat_handler import ReferenceSeatHandler
from agent.seats.runtime import install_handler, installed
from agent.settings import Settings


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    def clear() -> None:
        install_handler(None)
        setup_assistant.install(None)
        approval_classifier.install(None)

    clear()
    yield
    clear()


def test_with_an_llm_key_every_empty_plug_in_point_gets_the_reference() -> None:
    uninstall = install_reference(Settings(anthropic_api_key="k"))
    assert isinstance(installed(), ReferenceSeatHandler)
    assert isinstance(setup_assistant._installed, LlmSetupAssistant)
    assert isinstance(approval_classifier._installed, LlmApprovalClassifier)
    uninstall()
    assert installed() is None
    assert not setup_assistant.installed() and not approval_classifier.installed()


def test_without_an_llm_key_nothing_is_installed() -> None:
    install_reference(Settings(anthropic_api_key=""))()
    assert installed() is None
    assert not setup_assistant.installed() and not approval_classifier.installed()


def test_a_projects_own_pieces_are_kept_and_survive_shutdown() -> None:
    def own_seat(_work: object) -> None:
        return None

    def own_assistant(_ctx: object, _turns: object) -> object:
        return None

    install_handler(own_seat)
    setup_assistant.install(own_assistant)  # type: ignore[arg-type]
    uninstall = install_reference(Settings(anthropic_api_key="k"))
    assert installed() is own_seat
    assert setup_assistant._installed is own_assistant
    assert isinstance(approval_classifier._installed, LlmApprovalClassifier)
    uninstall()
    assert installed() is own_seat and setup_assistant._installed is own_assistant
    assert not approval_classifier.installed()


def test_without_the_sdk_nothing_is_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "agent.runtime.assistants", None)
    install_reference(Settings(anthropic_api_key="k"))
    assert installed() is None and not setup_assistant.installed()
