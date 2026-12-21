"""Settings model tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent.settings import Settings, get_settings, reset_settings_cache


def test_default_languages_parsing() -> None:
    s = Settings(agent_languages="en")
    assert s.languages == ("en",)


def test_multi_language_parsing() -> None:
    s = Settings(agent_languages="en, fr ,si")
    assert s.languages == ("en", "fr", "si")


def test_empty_language_segments_dropped() -> None:
    s = Settings(agent_languages="en,, ,fr")
    assert s.languages == ("en", "fr")


def test_is_per_user_flag() -> None:
    assert Settings(fabric_strategy="single").is_per_user is False
    assert Settings(fabric_strategy="per-user").is_per_user is True


def test_get_settings_caches() -> None:
    reset_settings_cache()
    a = get_settings()
    b = get_settings()
    assert a is b


def test_reset_settings_cache_clears() -> None:
    reset_settings_cache()
    a = get_settings()
    reset_settings_cache()
    b = get_settings()
    # New instance after reset
    assert a is not b


def test_invalid_fabric_strategy_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(fabric_strategy="badvalue")  # type: ignore[arg-type]


def test_has_llm_config_false_when_no_keys() -> None:
    s = Settings()
    assert s.has_llm_config is False


def test_has_llm_config_true_for_anthropic() -> None:
    s = Settings(anthropic_api_key="sk-ant-test")
    assert s.has_llm_config is True


def test_has_llm_config_true_for_openai() -> None:
    s = Settings(openai_api_key="sk-test")
    assert s.has_llm_config is True


def test_has_llm_config_true_for_any_provider() -> None:
    for field in ("xai_api_key", "google_api_key", "gemini_api_key", "cohere_api_key", "mistral_api_key"):
        s = Settings(**{field: "test-key"})
        assert s.has_llm_config is True, f"has_llm_config should be True when {field} is set"


def test_business_time_zone_defaults_to_utc_and_schedules_follow_it() -> None:
    assert Settings().business_timezone == "UTC"
    assert Settings().schedule_timezone == "UTC"
    assert Settings(business_timezone="Asia/Colombo").schedule_timezone == "Asia/Colombo"
    # A schedule zone set on its own still wins.
    assert Settings(business_timezone="Asia/Colombo",
                    schedule_default_timezone="Europe/London").schedule_timezone == "Europe/London"


def test_unknown_business_time_zone_is_refused() -> None:
    with pytest.raises(ValidationError, match="BUSINESS_TIMEZONE"):
        Settings(business_timezone="Colombo")


def test_an_unknown_schedule_time_zone_is_refused_at_startup() -> None:
    assert Settings(schedule_default_timezone="").schedule_timezone == "UTC"
    with pytest.raises(ValidationError, match="SCHEDULE_DEFAULT_TIMEZONE"):
        Settings(schedule_default_timezone="Colombo")
