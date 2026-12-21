"""Gap topics a project declares (CRADLE-DECISIONS.md #88)."""

from __future__ import annotations

import pytest

from agent.authz import Principal
from agent.authz.permissions import Permissions
from agent.seats import gaps
from agent.seats.authority import render_authority
from agent.toolkits.adapter import PLATFORM_TOOLS
from tests.fixtures.services import ap  # noqa: F401 — declares example_supplier_terms


def test_a_topic_is_declared_once_with_words_an_agent_can_read() -> None:
    gaps.declare_gap("example_vat_rate", "The VAT rate for each kind of item.")
    gaps.declare_gap("example_vat_rate", "The VAT rate for each kind of item.")  # same: no-op
    assert "example_vat_rate" in gaps.known_topics()
    with pytest.raises(ValueError, match="declared twice"):
        gaps.declare_gap("example_vat_rate", "Something else.")
    with pytest.raises(ValueError, match="lowercase"):
        gaps.declare_gap("example_VAT", "x")
    with pytest.raises(ValueError, match="description"):
        gaps.declare_gap("example_blank", "  ")


def test_an_agent_holding_report_gap_is_told_the_topics() -> None:
    tool = next(t for t in PLATFORM_TOOLS if t.name == "report_gap")
    agent = Principal(id="a", kind="agent", seat_id="00000000-0000-0000-0000-000000000001",
                      permissions=Permissions(capabilities=frozenset({"inbox:report_gap"})))
    text = render_authority(agent, [tool], {})
    assert "Always yours: report_gap." in text
    assert "\nGap topics for report_gap:\n- " in text  # other tests declare topics too
    assert "- example_supplier_terms: A supplier's payment terms: days and discount." in text
