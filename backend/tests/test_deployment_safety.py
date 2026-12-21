"""Safe to deploy: the JWT secret, readiness, and the pool size (readiness Task 7)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent import db
from agent.server import create_app
from agent.settings import DEFAULT_JWT_SECRET, Settings

_STRONG = "f" * 64


@pytest.mark.parametrize(("env", "strategy", "secret", "refused"), [
    ("LOCAL", "per-user", DEFAULT_JWT_SECRET, False),   # a developer's machine
    ("PROD", "single", DEFAULT_JWT_SECRET, False),      # no tokens are issued
    ("PROD", "per-user", DEFAULT_JWT_SECRET, True),
    ("DEV", "per-user", "short-secret", True),
    ("QA", "per-user", _STRONG, False),
])
def test_the_jwt_secret_is_checked_outside_local(env: str, strategy: str, secret: str,
                                                 refused: bool) -> None:
    problems = Settings(app_env=env, fabric_strategy=strategy, jwt_secret=secret,
                        app_db_url="postgresql://x/y").deployment_problems()
    assert bool(problems) is refused
    if refused:
        assert "JWT_SECRET" in problems[0] and "secrets.token_hex" in problems[0]


def test_the_server_refuses_to_start_with_the_placeholder_secret_in_prod() -> None:
    settings = Settings(app_env="PROD", fabric_strategy="per-user",
                        jwt_secret=DEFAULT_JWT_SECRET, app_db_url="postgresql://x/y")
    with pytest.raises(RuntimeError, match="Refusing to start with APP_ENV=PROD"):
        create_app(settings)


def test_single_fabric_is_always_ready() -> None:
    with TestClient(create_app(Settings(fabric_strategy="single"))) as c:
        assert c.get("/api/health/ready").json() == {"status": "ready", "database": "none"}


def test_per_user_is_ready_when_the_database_answers(per_user_client: TestClient) -> None:
    response = per_user_client.get("/api/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_per_user_is_not_ready_when_the_database_does_not_answer(
    per_user_client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Down:
        def connection(self, **_kwargs: Any) -> Any:
            raise OSError("connection refused")

    monkeypatch.setattr(per_user_client.app.state, "db_pool", Down())  # type: ignore[attr-defined]
    response = per_user_client.get("/api/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not ready", "database": "unreachable"}


def test_readiness_needs_no_token(per_user_client: TestClient) -> None:
    assert per_user_client.get("/api/health/ready").status_code == 200


def test_the_pool_size_comes_from_settings(per_user_settings: Settings,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    sizes: list[int] = []
    real = db.create_pool

    def spy(url: str, **kwargs: Any) -> db.DbPool:
        sizes.append(kwargs.get("max_size", 10))
        return real(url, **kwargs)

    monkeypatch.setattr(db, "create_pool", spy)
    settings = per_user_settings.model_copy(update={"app_db_pool_size": 7})
    with TestClient(create_app(settings)):
        pass
    assert sizes == [7]
