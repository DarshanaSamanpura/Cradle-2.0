"""Tests for agent/authz/facts.py, and facts in conditions — no database."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from agent.authz import facts as facts_mod
from agent.authz.conditions import InvalidCondition, holds, validate


class FakeConn:
    @contextmanager
    def transaction(self) -> Iterator[None]:
        yield


@pytest.fixture(autouse=True)
def _isolate() -> Iterator[None]:
    saved = dict(facts_mod._FACTS)
    yield
    facts_mod._FACTS.clear()
    facts_mod._FACTS.update(saved)


def test_a_fact_is_declared_once_by_a_plain_name() -> None:
    @facts_mod.fact("example_on_record")
    def on_record(conn: Any, args: Any) -> bool:
        return True

    assert "example_on_record" in facts_mod.known_facts()
    with pytest.raises(ValueError, match="twice"):
        facts_mod.fact("example_on_record")(lambda conn, args: False)
    with pytest.raises(ValueError, match="snake_case"):
        facts_mod.fact("On-Record")


def test_only_named_facts_are_computed_and_a_failing_one_is_absent() -> None:
    calls: list[str] = []

    @facts_mod.fact("example_good")
    def good(conn: Any, args: Any) -> int:
        calls.append("example_good")
        return 7

    @facts_mod.fact("example_bad")
    def bad(conn: Any, args: Any) -> int:
        raise RuntimeError("down")

    @facts_mod.fact("example_unused")
    def unused(conn: Any, args: Any) -> int:
        calls.append("example_unused")
        return 0

    names = facts_mod.referenced(["facts.example_good > 1 && facts.example_bad > 1", "facts.nope"])
    assert names == {"example_good", "example_bad", "nope"}
    assert facts_mod.compute(FakeConn(), names, {}) == {"example_good": 7}
    assert calls == ["example_good"]


def test_a_condition_on_an_absent_fact_fails_closed() -> None:
    assert holds("facts.example_on_record", {}, {}, {"example_on_record": True})
    assert not holds("facts.example_on_record", {}, {}, {})


def test_a_condition_naming_an_unknown_fact_is_refused_when_written() -> None:
    @facts_mod.fact("example_on_record")
    def on_record(conn: Any, args: Any) -> bool:
        return True

    assert validate("facts.example_on_record", [], [], facts_mod.known_facts()) == "facts.example_on_record"
    with pytest.raises(InvalidCondition, match="no such fact: on_recrd"):
        validate("facts.on_recrd", [], [], facts_mod.known_facts())
