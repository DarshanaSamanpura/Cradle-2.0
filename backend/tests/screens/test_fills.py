"""What a fill keeps — only the open form's fields, never what the person typed unless
they asked (CRADLE-DECISIONS.md #100)."""

from __future__ import annotations

from agent.screens import fills
from agent.screens.description import ScreenForm

FORM = ScreenForm.model_validate({"id": "example_estimate", "fields": [
    {"name": "labour_hours"}, {"name": "part"},
    {"name": "notes", "value": "brakes", "typed_by_person": True}]})


def test_only_the_forms_fields_are_kept_each_with_its_source() -> None:
    kept, dropped = fills.check(FORM, {
        "labour_hours": {"value": 1.5, "source": "the labour list"},
        "part": "BRK-22",
        "discount": {"value": "50%", "source": "your message"},
    }, [])
    assert kept == {"labour_hours": {"value": 1.5, "source": "the labour list"},
                    "part": {"value": "BRK-22", "source": ""}}
    assert dropped == [{"name": "discount", "why": fills.NOT_ON_FORM}]


def test_what_the_person_typed_is_kept_unless_they_asked() -> None:
    proposed = {"notes": {"value": "front brakes", "source": "your message"}}
    assert fills.check(FORM, proposed, []) == (
        {}, [{"name": "notes", "why": fills.TYPED}])
    kept, dropped = fills.check(FORM, proposed, ["notes"])
    assert kept == {"notes": {"value": "front brakes", "source": "your message"}}
    assert dropped == []


def test_values_are_plain_and_short() -> None:
    kept, dropped = fills.check(FORM, {
        "labour_hours": {"value": [1, 2]}, "part": {"value": "x" * 2_001},
    }, [])
    assert kept == {}
    assert dropped == [{"name": "labour_hours", "why": fills.NOT_A_VALUE},
                       {"name": "part", "why": fills.TOO_LONG}]


def test_nothing_kept_records_nothing_and_queues_nothing() -> None:
    turn = fills.FillScope("seat", "person", FORM)
    told = fills.fill(turn, {"discount": "50%"}, [])
    assert told["filled"] == [] and "unchanged" in told["note"]
    assert turn.outbox == []
