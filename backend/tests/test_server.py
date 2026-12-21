"""HTTP API contract tests — both single and per-user variants.

Per AGENT.md §8 the agent exposes /api/health, /api/me, and (in per-user
mode) /api/register and /api/login. These tests pin the response shape so
refactors don't silently break the frontend or wizard.
"""

from __future__ import annotations

import os
from typing import Any

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent import __version__, db
from agent.server import create_app
from agent.settings import Settings


def test_importing_the_server_forces_litellm_local_cost_map() -> None:
    """Importing agent.server must set LITELLM_LOCAL_MODEL_COST_MAP.

    LiteLLM otherwise fetches its model-cost map over the network on first use,
    and pydantic-settings never pushes .env values into os.environ, so a .env
    line alone cannot do this. docs/protocols/HARDENING-TASKS.md Task 1; the
    import that triggers it is this module's own `from agent.server import ...`.
    """
    assert os.environ.get("LITELLM_LOCAL_MODEL_COST_MAP") == "True"


# ══════════════════════════════════════════════════════════════════
#  Single-fabric variant
# ══════════════════════════════════════════════════════════════════


def test_single_health_returns_ok(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["agent"] == "TestAgent"
    assert body["fabric_strategy"] == "single"
    assert isinstance(body["languages"], list)


def test_single_me_returns_shared_fabric(client: TestClient) -> None:
    r = client.get("/api/me")
    assert r.status_code == 200
    body = r.json()
    assert body["fabric_strategy"] == "single"
    assert body["fabric"] == "local_testagent_shared"


def test_single_register_endpoint_absent(client: TestClient) -> None:
    # Per CLAUDE.md design: no auth surface in single mode.
    r = client.post("/api/register", json={"email": "x@y", "password": "p"})
    assert r.status_code == 404


def test_single_unknown_endpoint_404(client: TestClient) -> None:
    r = client.get("/api/nope")
    assert r.status_code == 404


# ══════════════════════════════════════════════════════════════════
#  Per-user variant
# ══════════════════════════════════════════════════════════════════


def _register(c: TestClient, email: str = "alice@example.com", pw: str = "pass1234") -> dict:
    r = c.post("/api/register", json={"email": email, "password": pw})
    assert r.status_code == 201, r.text
    return r.json()


def test_per_user_health_reports_per_user_strategy(per_user_client: TestClient) -> None:
    r = per_user_client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["fabric_strategy"] == "per-user"


def test_per_user_register_returns_token(per_user_client: TestClient) -> None:
    body = _register(per_user_client)
    assert "user_id" in body
    assert body["email"] == "alice@example.com"
    assert isinstance(body["token"], str) and body["token"].count(".") == 2


def test_per_user_register_duplicate_email_409(per_user_client: TestClient) -> None:
    _register(per_user_client)
    r = per_user_client.post(
        "/api/register",
        json={"email": "alice@example.com", "password": "another"},
    )
    assert r.status_code == 409


def test_per_user_login_round_trip(per_user_client: TestClient) -> None:
    _register(per_user_client, "bob@example.com", "secret-pw")
    r = per_user_client.post(
        "/api/login", json={"email": "bob@example.com", "password": "secret-pw"}
    )
    assert r.status_code == 200
    assert "token" in r.json()


def test_per_user_login_bad_password_401(per_user_client: TestClient) -> None:
    _register(per_user_client, "bob@example.com", "right")
    r = per_user_client.post(
        "/api/login", json={"email": "bob@example.com", "password": "wrong"}
    )
    assert r.status_code == 401


def test_per_user_login_unknown_email_401(per_user_client: TestClient) -> None:
    r = per_user_client.post(
        "/api/login", json={"email": "nope@example.com", "password": "x"}
    )
    assert r.status_code == 401


def test_per_user_me_requires_token(per_user_client: TestClient) -> None:
    r = per_user_client.get("/api/me")
    assert r.status_code == 401


def test_per_user_me_with_valid_token(per_user_client: TestClient) -> None:
    body = _register(per_user_client, "carol@example.com", "carol-pw")
    token = body["token"]
    r = per_user_client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    me = r.json()
    assert me["user_id"] == body["user_id"]
    assert me["email"] == "carol@example.com"
    assert me["fabric"] == f"local_testagent_user_{body['user_id']}"


def test_per_user_me_rejects_malformed_authorization(per_user_client: TestClient) -> None:
    r = per_user_client.get("/api/me", headers={"Authorization": "Token foo"})
    assert r.status_code == 401


def test_per_user_me_rejects_invalid_token(per_user_client: TestClient) -> None:
    r = per_user_client.get(
        "/api/me", headers={"Authorization": "Bearer not.a.valid.token"}
    )
    assert r.status_code == 401


# ── Registration seeds the new fabric ───────────────────────────────
# `per_user_client` already wires `fake_seed` (conftest.py); these tests use
# their own app instances so they can observe/fail the seed call directly.


def test_per_user_register_seeds_new_fabric(per_user_settings: Settings) -> None:
    calls: list[str | None] = []

    def tracking_seed(settings: Settings, *, user_id: str | None = None) -> dict[str, Any]:
        calls.append(user_id)
        return {"fabric": "f", "existing": 0, "loaded": 1, "skipped": 0}

    with TestClient(create_app(per_user_settings, seed_fn=tracking_seed)) as c:
        body = _register(c)

    assert calls == [body["user_id"]]


def test_per_user_register_rolls_back_user_on_seed_failure(per_user_settings: Settings) -> None:
    def failing_seed(settings: Settings, *, user_id: str | None = None) -> dict[str, Any]:
        raise RuntimeError("hippodb unreachable")

    with TestClient(create_app(per_user_settings, seed_fn=failing_seed)) as c:
        r = c.post(
            "/api/register", json={"email": "dana@example.com", "password": "pw123456"}
        )
        assert r.status_code == 503

        with psycopg.connect(per_user_settings.app_db_url, row_factory=dict_row) as conn:
            assert db.get_user_by_email(conn, "dana@example.com") is None

        # Retrying the same email must hit the seeder again (503), not a
        # stale 409 — proves the failed attempt's user row was rolled back.
        r2 = c.post(
            "/api/register", json={"email": "dana@example.com", "password": "pw123456"}
        )
        assert r2.status_code == 503


# ── Login re-ensures the returning user's fabric ────────────────────
# Covers the "fabric deleted out-of-band while the app kept running" case:
# a returning user's fabric gets a check-or-recreate on every login, and a
# failure there must never block login or touch the user row.


def test_per_user_login_ensures_fabric(per_user_settings: Settings) -> None:
    calls: list[str | None] = []

    def tracking_seed(settings: Settings, *, user_id: str | None = None) -> dict[str, Any]:
        calls.append(user_id)
        return {"fabric": "f", "existing": 1, "loaded": 0, "skipped": 1}

    with TestClient(create_app(per_user_settings, seed_fn=tracking_seed)) as c:
        body = _register(c, "erin@example.com", "pw123456")
        calls.clear()  # only care about the login call below

        r = c.post(
            "/api/login", json={"email": "erin@example.com", "password": "pw123456"}
        )
        assert r.status_code == 200

    assert calls == [body["user_id"]]


def test_per_user_login_succeeds_even_if_fabric_ensure_fails(
    per_user_settings: Settings,
) -> None:
    def working_seed(settings: Settings, *, user_id: str | None = None) -> dict[str, Any]:
        return {"fabric": "f", "existing": 0, "loaded": 1, "skipped": 0}

    def flaky_seed(settings: Settings, *, user_id: str | None = None) -> dict[str, Any]:
        raise RuntimeError("hippodb unreachable")

    # Register with a working seeder first (registration still hard-fails
    # on seed errors — only login is best-effort), then swap in the flaky
    # one for the login call itself.
    with TestClient(create_app(per_user_settings, seed_fn=working_seed)) as c:
        body = _register(c, "frank@example.com", "pw123456")

    with TestClient(create_app(per_user_settings, seed_fn=flaky_seed)) as c:
        r = c.post(
            "/api/login", json={"email": "frank@example.com", "password": "pw123456"}
        )
        assert r.status_code == 200
        assert r.json()["user_id"] == body["user_id"]
        assert "token" in r.json()
