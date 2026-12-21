"""Tests for agent/events/body.py — what survives the trip from return value to body."""

from __future__ import annotations

import enum
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import BaseModel

from agent.events.body import BodyError, to_body


class Status(enum.Enum):
    ACTIVE = "active"


class Opaque(enum.Enum):
    THING = object()


@dataclass
class Account:
    id: str
    balance: Decimal
    opened: date


class Transfer(BaseModel):
    id: str
    amount: Decimal


def test_plain_json_values_pass_through() -> None:
    value = {"a": [1, 2.5, "x", None, True]}
    assert to_body(value) == value


def test_money_becomes_a_string_never_a_float() -> None:
    """A float would silently change the amount."""
    assert to_body(Decimal("0.10")) == "0.10"


def test_scalars_with_no_json_type() -> None:
    moment = datetime(2026, 9, 29, 10, 0, tzinfo=UTC)
    uid = uuid.UUID(int=1)
    assert to_body([moment, date(2026, 9, 29), uid, Status.ACTIVE, Opaque.THING]) == [
        moment.isoformat(), "2026-09-29", str(uid), "active", "THING",
    ]


def test_dataclasses_and_pydantic_models_become_their_fields() -> None:
    assert to_body(Account("a1", Decimal("5.00"), date(2020, 1, 1))) == {
        "id": "a1", "balance": "5.00", "opened": "2020-01-01",
    }
    assert to_body(Transfer(id="t1", amount=Decimal("1.5"))) == {"id": "t1", "amount": "1.5"}


def test_sets_are_sorted_so_the_same_value_serializes_the_same_way() -> None:
    assert to_body({"c", "a", "b"}) == ["a", "b", "c"]
    assert len(to_body({1, "a"})) == 2  # unsortable: kept, order unspecified


def test_tuples_become_lists() -> None:
    assert to_body((1, (2, 3))) == [1, [2, 3]]


@pytest.mark.parametrize("value", [object(), {1: "non-string key"}, {"f": lambda: None}])
def test_anything_else_is_refused(value: object) -> None:
    with pytest.raises(BodyError):
        to_body(value)


def test_runaway_nesting_is_refused() -> None:
    deep: list[object] = []
    cursor = deep
    for _ in range(40):
        nxt: list[object] = []
        cursor.append(nxt)
        cursor = nxt
    with pytest.raises(BodyError, match="nested deeper"):
        to_body(deep)


def test_aware_timestamps_are_normalized_to_utc() -> None:
    """One offset for every instant, so a row filter on a timestamp reads the
    same as text and as time — see agent/authz/row_match.py."""
    ist = timezone(timedelta(hours=5, minutes=30))
    assert to_body(datetime(2026, 9, 29, 10, 0, tzinfo=ist)) == "2026-09-29T04:30:00+00:00"
    assert to_body(datetime(2026, 9, 29, 10, 0)) == "2026-09-29T10:00:00"  # naive: untouched


def test_pydantic_fields_follow_the_same_rules() -> None:
    class Stamped(BaseModel):
        at: datetime
        amount: Decimal

    ist = timezone(timedelta(hours=5, minutes=30))
    assert to_body(Stamped(at=datetime(2026, 9, 29, 10, 0, tzinfo=ist), amount=Decimal("1.10"))) == {
        "at": "2026-09-29T04:30:00+00:00", "amount": "1.10",
    }
