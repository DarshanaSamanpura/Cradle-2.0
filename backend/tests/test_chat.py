"""Chat handler tests."""

from __future__ import annotations

import pytest

from agent.chat import ChatHandler, EchoHandler, make_handler
from agent.settings import Settings

# ── EchoHandler ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_echo_handler_yields_user_id_marker_and_text() -> None:
    h = EchoHandler()
    chunks = [c async for c in h.respond("hello", user_id="u1")]
    assert "[u1]" in chunks[0]
    assert "hello" in "".join(chunks)


@pytest.mark.asyncio
async def test_echo_handler_handles_anon_user() -> None:
    h = EchoHandler()
    chunks = [c async for c in h.respond("hi", user_id=None)]
    assert "[anon]" in chunks[0]
    assert "hi" in "".join(chunks)


def test_echo_handler_satisfies_protocol() -> None:
    assert isinstance(EchoHandler(), ChatHandler)


def test_echo_handler_has_name() -> None:
    assert EchoHandler.name == "echo"


# ── make_handler factory ────────────────────────────────────────────


def test_make_handler_returns_echo_when_no_api_key() -> None:
    s = Settings(anthropic_api_key="")
    h = make_handler(s)
    assert isinstance(h, EchoHandler)


def test_make_handler_returns_echo_when_sdk_not_importable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With a key set but the SDK (or the runtime built on it) unimportable, chat
    falls back to echo instead of failing — a clone that skipped `make install`."""
    import sys

    monkeypatch.setitem(sys.modules, "agent.runtime.chat_handler", None)
    assert isinstance(make_handler(Settings(anthropic_api_key="key")), EchoHandler)


def test_make_handler_returns_echo_when_no_provider_keys() -> None:
    s = Settings(anthropic_api_key="", openai_api_key="", xai_api_key="")
    assert isinstance(make_handler(s), EchoHandler)


@pytest.mark.parametrize("key", ["anthropic_api_key", "openai_api_key"])
def test_make_handler_returns_the_reference_handler_with_any_provider_key(key: str) -> None:
    from agent.runtime.chat_handler import SdkChatHandler

    assert isinstance(make_handler(Settings(**{key: "k"})), SdkChatHandler)


@pytest.mark.asyncio
async def test_echo_handler_names_the_agent_seat_it_was_given() -> None:
    from agent.chat import ChatTarget

    target = ChatTarget(seat_id="s", agent_id="a", title="AP Matching", job="", fabric="f",
                        adapter=None)
    chunks = [c async for c in EchoHandler().respond("hi", "u1", target)]
    assert "→ AP Matching" in chunks[0]
