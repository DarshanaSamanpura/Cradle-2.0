"""Every HippoDb client Cradle opens carries HIPPODB_API_KEY when it is set
(CRADLE-DECISIONS.md #109) — and none when it is not, for a local engine."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from agent import hippo
from agent.runtime import session as session_mod
from agent.runtime.session import SessionSpec, open_session
from agent.seats.lessons import hippo_client
from agent.settings import Settings
from scripts import seed_load

BACKEND = Path(__file__).resolve().parents[1]


def _sent_headers(client: Any) -> httpx.Headers:
    """The headers one real request from `client` carries, caught before the wire."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"fabrics": []})

    client._client._transport = httpx.MockTransport(answer)

    async def call() -> None:
        try:
            await client.list_fabrics()
        finally:
            await client.close()

    asyncio.run(call())
    return seen[0].headers


def test_a_key_is_sent_as_a_bearer_token() -> None:
    client = hippo.open_client("http://hippo.test", "acme", "hdb_live_x")

    assert _sent_headers(client)["Authorization"] == "Bearer hdb_live_x"


def test_no_key_sends_no_authorization_header() -> None:
    client = hippo.open_client("http://hippo.test", "acme")

    assert "Authorization" not in _sent_headers(client)


class _Opened:
    """Records what `open_client` was asked for, and answers like an empty engine."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def __call__(self, base_url: str, fabric: str, api_key: str = "") -> Any:
        self.calls.append((base_url, fabric, api_key))
        return self

    async def create_fabric(self) -> dict[str, Any]:
        return {}

    async def list_concepts(self, limit: int) -> dict[str, Any]:
        return {"concepts": []}

    async def manifest(self) -> str:
        return ""

    async def close(self) -> None:
        return None


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> _Opened:
    box = _Opened()
    monkeypatch.setattr(hippo, "open_client", box)
    return box


def test_the_teach_corrections_job_opens_clients_with_the_key(opened: _Opened) -> None:
    hippo_client("http://hippo.test", "k1")("seat_fabric")

    assert opened.calls == [("http://hippo.test", "seat_fabric", "k1")]


def test_seeding_opens_clients_with_the_key(opened: _Opened) -> None:
    settings = Settings(hippodb_url="http://hippo.test", hippodb_api_key="k2")

    client = seed_load._load_client(settings)
    client.ensure_fabric("acme")
    client.list_concept_labels("acme")

    assert opened.calls == [("http://hippo.test", "acme", "k2")] * 2


def test_an_agent_session_opens_its_client_with_the_key(
    opened: _Opened, monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    settings = Settings(hippodb_url="http://hippo.test", hippodb_api_key="k3")

    asyncio.run(open_session(settings, SessionSpec("acme_seat_1", "You are X.")))

    assert opened.calls[0] == ("http://hippo.test", "acme_seat_1", "k3")


def _builds_hippo_client(path: Path) -> bool:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name == "HippoClient":
                return True
    return False


def test_no_hippo_client_is_built_anywhere_else() -> None:
    """A HippoClient built directly would go out without the key."""
    offenders = [
        str(path.relative_to(BACKEND))
        for folder in ("agent", "scripts")
        for path in (BACKEND / folder).rglob("*.py")
        if path.name != "hippo.py" and _builds_hippo_client(path)
    ]
    assert offenders == []
