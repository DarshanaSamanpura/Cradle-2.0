"""Tests for backend/scripts/audit_decisions.py.

Pure table-parsing and duplicate-detection logic — no git involved here at
all (that's fix_decisions.py's job). See test_fix_decisions.py for the
git-blame-based renumbering this script's output feeds into.
"""

from __future__ import annotations

import pytest

from scripts import audit_decisions as audit

TABLE_HEADER = "| # | Date | Decision | Rationale | Supersedes |\n|---|------|----------|-----------|------------|\n"

UNIQUE_TABLE = (
    TABLE_HEADER
    + "| 1 | 2026-09-01 | Initialized via Cradle wizard | First entry | — |\n"
    + "| 2 | 2026-09-16 | Use per-user fabric | Privacy requirement | — |\n"
)

DUPLICATE_TABLE = (
    TABLE_HEADER
    + "| 1 | 2026-09-01 | Initialized via Cradle wizard | First entry | — |\n"
    + "| 2 | 2026-09-18 | Use per-user fabric | branch A | — |\n"
    + "| 2 | 2026-09-20 | Use JWT auth | branch B | — |\n"
)


def test_parse_rows_extracts_every_field() -> None:
    rows = audit.parse_rows(UNIQUE_TABLE)
    assert len(rows) == 2
    assert rows[0] == audit.DecisionRow(
        number=1,
        date="2026-09-01",
        decision="Initialized via Cradle wizard",
        rationale="First entry",
        supersedes="—",
        line_no=3,
    )
    assert rows[1].number == 2
    assert rows[1].decision == "Use per-user fabric"


def test_parse_rows_skips_header_and_separator() -> None:
    rows = audit.parse_rows(TABLE_HEADER)
    assert rows == []


def test_parse_rows_skips_prose_and_blank_lines() -> None:
    content = "# Decisions log\n\n> Some prose about the convention.\n\n" + UNIQUE_TABLE
    rows = audit.parse_rows(content)
    assert [r.number for r in rows] == [1, 2]


def test_parse_rows_line_numbers_are_1_indexed_and_match_source() -> None:
    rows = audit.parse_rows(UNIQUE_TABLE)
    lines = UNIQUE_TABLE.splitlines()
    for row in rows:
        assert lines[row.line_no - 1].startswith(f"| {row.number} |")


def test_find_duplicate_numbers_empty_when_all_unique() -> None:
    rows = audit.parse_rows(UNIQUE_TABLE)
    assert audit.find_duplicate_numbers(rows) == {}


def test_find_duplicate_numbers_groups_colliding_rows() -> None:
    rows = audit.parse_rows(DUPLICATE_TABLE)
    duplicates = audit.find_duplicate_numbers(rows)
    assert set(duplicates) == {2}
    assert [r.decision for r in duplicates[2]] == ["Use per-user fabric", "Use JWT auth"]


def test_find_duplicate_numbers_handles_three_way_collision() -> None:
    content = TABLE_HEADER + "".join(
        f"| 2 | 2026-09-{d:02d} | Decision {d} | rationale | — |\n" for d in (10, 12, 14)
    )
    rows = audit.parse_rows(content)
    duplicates = audit.find_duplicate_numbers(rows)
    assert len(duplicates[2]) == 3


@pytest.fixture
def _patch_decisions_md(tmp_path, monkeypatch: pytest.MonkeyPatch):
    def _apply(content: str):
        decisions_md = tmp_path / "DECISIONS.md"
        decisions_md.write_text(content, encoding="utf-8")
        monkeypatch.setattr(audit, "DECISIONS_MD", decisions_md)
        monkeypatch.setattr(audit, "ROOT", tmp_path)

    return _apply


def test_main_returns_0_when_unique(_patch_decisions_md, capsys) -> None:
    _patch_decisions_md(UNIQUE_TABLE)
    assert audit.main() == 0
    assert "unique" in capsys.readouterr().out


def test_main_returns_1_and_reports_line_numbers(_patch_decisions_md, capsys) -> None:
    _patch_decisions_md(DUPLICATE_TABLE)
    assert audit.main() == 1
    out = capsys.readouterr().out
    assert "# 2 claimed by 2 rows" in out
    assert "line 4" in out
    assert "line 5" in out
    assert "make fix-decisions" in out


def test_main_returns_2_when_file_missing(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audit, "DECISIONS_MD", tmp_path / "missing.md")
    assert audit.main() == 2


# ── Two logs: the project's and Cradle's (CRADLE-DECISIONS.md #59) ──


def test_the_same_number_in_both_logs_is_no_collision(_patch_decisions_md, tmp_path,
                                                      capsys) -> None:
    _patch_decisions_md(UNIQUE_TABLE)  # the project's #1, #2
    (tmp_path / audit.CRADLE_NAME).write_text(UNIQUE_TABLE, encoding="utf-8")  # Cradle's #1, #2
    assert audit.main() == 0
    out = capsys.readouterr().out
    assert out.count("every decision number is unique") == 2


def test_a_duplicate_in_cradles_log_is_reported_with_its_own_fix(_patch_decisions_md, tmp_path,
                                                                 capsys) -> None:
    _patch_decisions_md(UNIQUE_TABLE)
    (tmp_path / audit.CRADLE_NAME).write_text(DUPLICATE_TABLE, encoding="utf-8")
    assert audit.main() == 1
    assert "fix_decisions.py --cradle" in capsys.readouterr().out


def test_every_row_of_cradles_log_parses() -> None:
    """Cradle's log only — a project's own DECISIONS.md is the project's. A row the
    parser skips (a bare '|' in its text) is a row whose duplicate goes unseen."""
    from pathlib import Path

    log = Path(__file__).resolve().parent.parent.parent / "docs" / "decisions" / audit.CRADLE_NAME
    text = log.read_text(encoding="utf-8")
    numbers = [r.number for r in audit.parse_rows(text)]
    table_rows = [line for line in text.splitlines() if line.startswith("| ") and
                  line.split("|")[1].strip().isdigit()]
    assert numbers[0] == 2 and len(numbers) == len(table_rows)
