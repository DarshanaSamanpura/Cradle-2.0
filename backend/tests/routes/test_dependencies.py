"""Tests for agent/routes/dependencies.py.

Placed under tests/routes/ to mirror agent/routes/ 1:1, per backend/CLAUDE.md.
"""

from __future__ import annotations

from typing import Any

import pytest

from agent.routes import dependencies


class _FakeRequest:
    """Minimal stand-in for a Starlette Request — these providers only ever read
    ``request.app.state``, so building a real one would test Starlette, not us.
    """

    def __init__(self, **state: Any) -> None:
        self.app = type("_App", (), {"state": type("_State", (), state)})()


def test_get_db_pool_returns_the_pool_on_app_state() -> None:
    sentinel = object()
    request = _FakeRequest(db_pool=sentinel)
    assert dependencies.get_db_pool(request) is sentinel  # type: ignore[arg-type]


def test_get_db_pool_raises_when_no_pool_is_configured() -> None:
    """Single-fabric mode has no app database, so app.state.db_pool is None. A
    route reaching here is a wiring bug and must say so, rather than surfacing
    as an AttributeError or a confusing 500 much later.
    """
    request = _FakeRequest(db_pool=None)
    with pytest.raises(RuntimeError, match="single-fabric"):
        dependencies.get_db_pool(request)  # type: ignore[arg-type]
