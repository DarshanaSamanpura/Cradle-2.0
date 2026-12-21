"""Tests for agent/org_templates — every shipped template is valid, and the
validator refuses each way a template could describe something that is not a
chart."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from agent.org_templates import PATTERNS, TemplateError, load_templates, parse


def _minimal() -> dict[str, Any]:
    return {
        "key": "tiny", "name": "Tiny", "version": 1, "description": "A tiny chart.",
        "positions": [
            {"key": "boss", "title": "Boss", "description": "Runs it.", "reports_to": None,
             "groups": ["bosses"], "system_administrator": True},
            {"key": "clerk", "title": "Clerk", "description": "Files things.",
             "reports_to": "boss"},
            {"key": "filer", "title": "Filer", "description": "Reads mail.",
             "reports_to": "clerk", "seat_type": "agent", "pattern": "intake_and_triage"},
        ],
    }


# ── The shipped templates ───────────────────────────────────────────


SHIPPED = {"adult_care", "catering_events", "accounting_firm", "hospital",
           "airport_ground_operations", "warehouse_distribution", "retail_chain", "hotel",
           "manufacturing_plant", "property_management"}


def test_every_shipped_template_is_valid() -> None:
    """Cradle's ten are present, and every template in the folder — a project's
    own included (the plan's Organization and agents task adds one) — is valid."""
    templates = load_templates()
    assert SHIPPED <= set(templates), SHIPPED - set(templates)
    for template in templates.values():
        for p in template.positions:
            assert p.seat_type == "human" or p.pattern in PATTERNS
        assert template.system_administrator.seat_type == "human"


def test_cradles_templates_have_a_system_administrator_under_the_root() -> None:
    """CRADLE-DECISIONS.md #98: every chart marks the one who runs the system."""
    for key in SHIPPED:
        template = load_templates()[key]
        marked = template.system_administrator
        assert (marked.key, marked.title) == ("system_administrator", "System Administrator")
        assert marked.reports_to == template.root.key


def test_the_adult_care_ap_branch_is_the_worked_example() -> None:
    """VIRTUAL-EMPLOYEES.md §8: the AP Accountant and four agent seats."""
    branch = load_templates()["adult_care"].branch("ap_accountant")
    assert [p.title for p in branch] == ["AP Accountant", "AP Intake", "AP Matching",
                                         "AP Chasing", "AP Payment Preparation"]
    assert [p.seat_type for p in branch[1:]] == ["agent"] * 4


def test_a_branch_lists_parents_before_children() -> None:
    template = parse(_minimal(), "tiny")
    assert [p.key for p in template.branch("boss")] == ["boss", "clerk", "filer"]
    assert template.ref == "tiny@1"
    with pytest.raises(TemplateError):
        template.branch("nobody")


# ── The validator ───────────────────────────────────────────────────


def _add(*extra: dict[str, Any]) -> Any:
    return lambda raw: raw["positions"].extend(extra)


def _edit(index: int, **fields: Any) -> Any:
    return lambda raw: raw["positions"][index].update(fields)


_BREAKS: dict[str, Any] = {
    "bad key": _edit(1, key="Clerk-1"),
    "two roots": _edit(1, reports_to=None),
    "unknown manager": _edit(1, reports_to="ghost"),
    "beneath an agent": _add({"key": "x", "title": "X", "description": "x",
                              "reports_to": "filer"}),
    "agent root": _edit(0, seat_type="agent", pattern="watch_and_alert", groups=[]),
    "agent with groups": _edit(2, groups=["clerks"]),
    "human with a pattern": _edit(1, pattern="watch_and_alert"),
    "agent without a pattern": _edit(2, pattern=None),
    "unknown seat type": _edit(1, seat_type="robot"),
    "duplicate key": _edit(2, key="clerk"),
    "cycle": _add({"key": "a", "title": "A", "description": "a", "reports_to": "b"},
                  {"key": "b", "title": "B", "description": "b", "reports_to": "a"}),
    "empty title": _edit(1, title="  "),
    "bad version": lambda raw: raw.update(version=0),
    "no positions": lambda raw: raw.update(positions=[]),
    "wrong file name": lambda raw: raw.update(key="other"),
    "no system administrator": _edit(0, system_administrator=False),
    "two system administrators": _edit(1, system_administrator=True),
    "an agent system administrator": lambda raw: (
        _edit(0, system_administrator=False)(raw), _edit(2, system_administrator=True)(raw)),
    "system administrator not a flag": _edit(0, system_administrator="yes"),
}


def _broken(change: str) -> dict[str, Any]:
    raw = copy.deepcopy(_minimal())
    _BREAKS[change](raw)
    return raw


@pytest.mark.parametrize("change", sorted(_BREAKS))
def test_the_validator_refuses(change: str) -> None:
    with pytest.raises(TemplateError):
        parse(_broken(change), "tiny")


def test_a_template_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(TemplateError):
        parse([], "tiny")


def test_loading_refuses_invalid_json(tmp_path: Path) -> None:
    (tmp_path / "tiny.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(TemplateError, match="not valid JSON"):
        load_templates(tmp_path)


def test_loading_reads_every_file(tmp_path: Path) -> None:
    (tmp_path / "tiny.json").write_text(json.dumps(_minimal()), encoding="utf-8")
    assert list(load_templates(tmp_path)) == ["tiny"]
