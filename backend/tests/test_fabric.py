"""Fabric resolution tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent import fabric
from agent.settings import Settings

# ── Single-fabric ───────────────────────────────────────────────────


def test_single_fabric_env_agent_prefix() -> None:
    s = Settings(fabric_strategy="single", app_env="LOCAL", agent_name="Acorn")
    assert fabric.resolve_fabric_name(s) == "local_acorn_shared"
    assert fabric.resolve_fabric_name(s, user_id="anything") == "local_acorn_shared"


def test_single_fabric_name_override() -> None:
    s = Settings(fabric_strategy="single", fabric_name="myfabric")
    assert fabric.resolve_fabric_name(s) == "myfabric_shared"


def test_shared_fabric_name_helper() -> None:
    s = Settings(app_env="QA", agent_name="Acorn")
    assert fabric.shared_fabric_name(s) == "qa_acorn_shared"


# ── Per-user fabric ─────────────────────────────────────────────────


def test_per_user_fabric_env_agent_prefix() -> None:
    s = Settings(fabric_strategy="per-user", app_env="DEV", agent_name="Acorn")
    assert fabric.resolve_fabric_name(s, user_id="abc-123") == "dev_acorn_user_abc-123"


def test_per_user_fabric_name_override() -> None:
    s = Settings(fabric_strategy="per-user", fabric_name="myfabric")
    assert fabric.resolve_fabric_name(s, user_id="abc-123") == "myfabric_user_abc-123"


def test_per_user_fabric_requires_user_id() -> None:
    s = Settings(fabric_strategy="per-user")
    with pytest.raises(ValueError, match="requires user_id"):
        fabric.resolve_fabric_name(s, user_id=None)
    with pytest.raises(ValueError):
        fabric.resolve_fabric_name(s, user_id="")


# ── Lowercasing ─────────────────────────────────────────────────────


def test_fabric_output_is_lowercase() -> None:
    s = Settings(fabric_strategy="single", app_env="PROD", agent_name="MyAgent")
    assert fabric.resolve_fabric_name(s) == "prod_myagent_shared"


def test_fabric_name_override_is_lowercased() -> None:
    s = Settings(fabric_strategy="per-user", fabric_name="MyFabric")
    assert fabric.resolve_fabric_name(s, user_id="abc-123") == "myfabric_user_abc-123"


# ── Settings validation ─────────────────────────────────────────────


def test_app_env_accepts_all_valid_values() -> None:
    for env in ("LOCAL", "DEV", "QA", "PROD"):
        s = Settings(app_env=env)
        assert s.app_env == env


def test_app_env_normalises_to_upper() -> None:
    s = Settings(app_env="dev")
    assert s.app_env == "DEV"


def test_app_env_rejects_unknown_value() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="STAGING")


def test_fabric_name_rejects_spaces() -> None:
    with pytest.raises(ValidationError):
        Settings(fabric_name="my fabric")


def test_fabric_name_empty_is_valid() -> None:
    s = Settings(fabric_name="")
    assert s.fabric_name == ""


# ── A product name is a display name; fabric names are slugs (CRADLE-DECISIONS.md #57) ──


@pytest.mark.parametrize(("name", "expected"), [
    ("Garage Desk", "local_garage_desk_user_u1"),
    ("Acorn", "local_acorn_user_u1"),          # plain names keep their fabrics
    ("my-agent_2", "local_my-agent_2_user_u1"),
    ("Café & Co.", "local_caf_co_user_u1"),
])
def test_a_product_name_with_spaces_never_reaches_a_fabric_name(name: str, expected: str) -> None:
    s = Settings(fabric_strategy="per-user", app_env="LOCAL", agent_name=name)
    assert fabric.resolve_fabric_name(s, user_id="u1") == expected
    assert " " not in fabric.shared_fabric_name(s)
