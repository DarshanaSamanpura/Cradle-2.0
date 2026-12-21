"""Tests for agent/events/event.py — the envelope."""

from __future__ import annotations

import json

import pytest

from agent.events import SCHEMA, Event, event_key
from agent.events.event import capability_of_key
from tests.events.conftest import make_event


def test_event_key_follows_the_catalog_naming() -> None:
    assert event_key("example_employee:read", "succeeded") == "example_employee.read.succeeded"
    assert make_event("example_employee:archive", outcome="failed").key == "example_employee.archive.failed"


@pytest.mark.parametrize(
    ("key", "capability"),
    [
        ("example_employee.read.succeeded", "example_employee:read"),
        ("example_employee.read.failed", "example_employee:read"),
        ("example_employee.read", None),
        ("example_employee.read.maybe", None),
        ("employee..succeeded", None),
        ("a.b.c.succeeded", None),
    ],
)
def test_capability_of_key(key: str, capability: str | None) -> None:
    assert capability_of_key(key) == capability


def test_the_wire_form_is_a_header_and_a_body() -> None:
    event = make_event("example_employee:get", body={"id": "e1", "name": "Ada"}, entity_id="e1",
                       correlation_id="req-9")
    wire = json.loads(event.to_json())

    assert set(wire) == {"header", "body"}
    assert wire["body"] == {"id": "e1", "name": "Ada"}
    header = wire["header"]
    assert header["schema"] == SCHEMA
    assert header["type"] == "example_employee.get.succeeded"
    assert header["entity"] == {"type": "example_employee", "id": "e1"}
    assert header["actor"] == {"id": "u1", "kind": "human", "acting_for": "u1",
                               "on_behalf_of": None}
    assert header["correlation_id"] == "req-9"


def test_json_round_trip() -> None:
    event = make_event(body=[{"id": "e1"}, {"id": "e2"}], entity_id=None, tenant_id="t1")
    assert Event.from_json(event.to_json()) == event


def test_the_type_is_derived_never_read_from_the_wire() -> None:
    """A forged "type" must not let an event pass as another kind."""
    wire = json.loads(make_event("example_employee:read").to_json())
    wire["header"]["type"] = "example_employee.archive.succeeded"
    assert Event.from_json(json.dumps(wire)).key == "example_employee.read.succeeded"


def test_with_body_leaves_the_original_untouched() -> None:
    event = make_event(body={"salary": 1})
    stripped = event.with_body({})
    assert event.body == {"salary": 1} and stripped.body == {}
    assert stripped.header is event.header


def test_each_event_has_its_own_id() -> None:
    assert make_event().header.id != make_event().header.id


@pytest.mark.parametrize(
    "raw",
    [
        "[]",
        "not json",
        json.dumps({"body": {}}),
        make_event().to_json().replace(SCHEMA, "cradle.event/0"),
        make_event().to_json().replace('"succeeded"', '"maybe"'),
    ],
)
def test_malformed_json_is_rejected(raw: str) -> None:
    with pytest.raises((ValueError, KeyError, TypeError)):
        Event.from_json(raw)
