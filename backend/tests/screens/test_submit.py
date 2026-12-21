"""Comparing what was filled with what the person saved (CRADLE-DECISIONS.md #102)."""

from __future__ import annotations

from agent.screens.submit import changed_fields, same


def test_a_form_sends_text_and_that_is_not_a_change() -> None:
    assert same(1.5, "1.50") and same("BRK-22", " BRK-22 ") and same(None, "")
    assert not same(1.5, "2") and not same("BRK-22", "BRK-23") and not same(True, "1.0")


def test_only_filled_fields_the_form_sent_count() -> None:
    filled = {"labour_hours": {"value": 1.5}, "notes": {"value": "brakes"},
              "price": {"value": 120}}
    submitted = {"labour_hours": "2", "price": 120, "part": "BRK-22"}  # notes not sent
    assert changed_fields(filled, submitted) == ["labour_hours"]
