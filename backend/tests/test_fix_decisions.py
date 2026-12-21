"""Tests for backend/scripts/fix_decisions.py.

Two layers, deliberately kept separate:

- Unit tests for `plan_renumbering`/`apply_renumbering`/`cascade_cross_references`
  against a faked `blame_line`/`subprocess.run` — fast, no real git needed,
  exercise the renumbering logic itself in isolation.
- A handful of real-git integration tests (`_git_repo` fixture: an actual
  `git init` + real commits with controlled author dates) that reproduce
  the exact scenario this tool exists for — two branches independently
  claiming the same "next available" decision number, merged, conflict
  resolved by keeping both rows — end to end through `main()`. Git's own
  handling of an uncommitted line (blamed as "Not Committed Yet" with the
  current time, not an error) is a real, easy-to-get-wrong subtlety that a
  mocked test would hide, so this scenario is exercised against real git,
  not a fake.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from scripts import audit_decisions as audit
from scripts import fix_decisions as fix

TABLE_HEADER = "| # | Date | Decision | Rationale | Supersedes |\n|---|------|----------|-----------|------------|\n"


# ── Unit tests: plan_renumbering (faked blame) ─────────────────────────


def _row(number: int, line_no: int, decision: str = "x", supersedes: str = "—") -> audit.DecisionRow:
    return audit.DecisionRow(
        number=number,
        date="2026-09-01",
        decision=decision,
        rationale="r",
        supersedes=supersedes,
        line_no=line_no,
    )


def test_plan_renumbering_keeps_earliest_bumps_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [_row(2, 10, "earliest"), _row(2, 11, "latest")]
    blames = {10: fix.Blame("c1", 1000), 11: fix.Blame("c2", 2000)}
    monkeypatch.setattr(fix, "blame_line", lambda path, line_no: blames[line_no])

    mapping, unresolved = fix.plan_renumbering({2: rows}, all_numbers={1, 2})

    assert unresolved == []
    assert mapping == {11: 3}  # line 10 (earliest) keeps 2; line 11 bumped to 3


def test_plan_renumbering_three_way_collision_preserves_chronological_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [_row(2, 10, "a"), _row(2, 11, "b"), _row(2, 12, "c")]
    # File order != chronological order, on purpose: line 11 is actually the
    # earliest of the three, line 10 the middle, line 12 the latest.
    blames = {10: fix.Blame("c1", 2000), 11: fix.Blame("c2", 1000), 12: fix.Blame("c3", 3000)}
    monkeypatch.setattr(fix, "blame_line", lambda path, line_no: blames[line_no])

    mapping, unresolved = fix.plan_renumbering({2: rows}, all_numbers={1, 2})

    assert unresolved == []
    # line 11 (earliest, time=1000) keeps 2 -> not in mapping.
    assert 11 not in mapping
    # Losers get the next free numbers *in chronological order*: line 10
    # (time=2000) before line 12 (time=3000).
    assert mapping[10] == 3
    assert mapping[12] == 4


def test_plan_renumbering_new_numbers_start_above_global_max(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [_row(2, 10), _row(2, 11)]
    blames = {10: fix.Blame("c1", 1000), 11: fix.Blame("c2", 2000)}
    monkeypatch.setattr(fix, "blame_line", lambda path, line_no: blames[line_no])

    # Table already has a decision #9 elsewhere (unrelated to the collision).
    mapping, _ = fix.plan_renumbering({2: rows}, all_numbers={1, 2, 9})

    assert mapping == {11: 10}  # not 3 — must not collide with the existing #9


def test_plan_renumbering_two_independent_groups_dont_collide(monkeypatch: pytest.MonkeyPatch) -> None:
    group_2 = [_row(2, 10), _row(2, 11)]
    group_5 = [_row(5, 20), _row(5, 21)]
    blames = {
        10: fix.Blame("c1", 1000),
        11: fix.Blame("c2", 2000),
        20: fix.Blame("c3", 500),
        21: fix.Blame("c4", 600),
    }
    monkeypatch.setattr(fix, "blame_line", lambda path, line_no: blames[line_no])

    mapping, unresolved = fix.plan_renumbering({2: group_2, 5: group_5}, all_numbers={1, 2, 5})

    assert unresolved == []
    assigned = set(mapping.values())
    assert len(assigned) == 2  # both losers got distinct new numbers
    assert assigned.isdisjoint({1, 2, 5})


def test_plan_renumbering_reports_unresolved_when_blame_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [_row(2, 10), _row(2, 11)]
    monkeypatch.setattr(fix, "blame_line", lambda path, line_no: None if line_no == 11 else fix.Blame("c1", 1000))

    mapping, unresolved = fix.plan_renumbering({2: rows}, all_numbers={1, 2})

    assert mapping == {}
    assert len(unresolved) == 1
    assert "line 11" in unresolved[0]


# ── Unit tests: apply_renumbering ──────────────────────────────────────


def test_apply_renumbering_rewrites_only_the_targeted_rows_number() -> None:
    content = TABLE_HEADER + "| 2 | 2026-09-18 | Use per-user fabric | branch A | — |\n" + "| 2 | 2026-09-20 | Use JWT auth | branch B | — |\n"
    rows = audit.parse_rows(content)
    lines = content.splitlines(keepends=True)

    new_content, cascades = fix.apply_renumbering(lines, rows, {4: 3})

    assert cascades == []
    result_rows = audit.parse_rows(new_content)
    assert [r.number for r in result_rows] == [2, 3]
    # Decision/rationale text untouched.
    assert result_rows[1].decision == "Use JWT auth"


def test_apply_renumbering_does_not_touch_decision_text_containing_the_old_number() -> None:
    # "2" appears inside the decision text too — must not get mangled.
    content = TABLE_HEADER + "| 2 | 2026-09-18 | Ship v2 of the fabric | branch A | — |\n" + "| 2 | 2026-09-20 | Use JWT auth | branch B | — |\n"
    rows = audit.parse_rows(content)
    lines = content.splitlines(keepends=True)

    new_content, _ = fix.apply_renumbering(lines, rows, {4: 3})

    result_rows = audit.parse_rows(new_content)
    assert result_rows[0].decision == "Ship v2 of the fabric"
    assert result_rows[1].number == 3


def test_apply_renumbering_cascades_supersedes_column() -> None:
    content = (
        TABLE_HEADER
        + "| 2 | 2026-09-18 | Old approach | branch A | — |\n"
        + "| 2 | 2026-09-20 | Newer approach | branch B | — |\n"
        + "| 4 | 2026-09-25 | Follow-up | supersedes case | 2 |\n"
    )
    rows = audit.parse_rows(content)
    lines = content.splitlines(keepends=True)

    # Line 5 (the "Newer approach" row) is the one that moved, to #5.
    new_content, cascades = fix.apply_renumbering(lines, rows, {4: 5})

    result_rows = audit.parse_rows(new_content)
    assert result_rows[2].supersedes == "5"
    assert cascades == [(5, 2, 5)]


def test_apply_renumbering_preserves_trailing_newline_on_cascaded_row() -> None:
    content = (
        TABLE_HEADER
        + "| 2 | 2026-09-18 | Old | branch A | — |\n"
        + "| 2 | 2026-09-20 | New | branch B | — |\n"
        + "| 4 | 2026-09-25 | Follow-up | s | 2 |\n"
    )
    rows = audit.parse_rows(content)
    lines = content.splitlines(keepends=True)

    new_content, _ = fix.apply_renumbering(lines, rows, {4: 5})

    assert new_content.endswith("\n")
    assert new_content.count("\n") == content.count("\n")


def test_apply_renumbering_no_cascade_when_supersedes_is_a_dash() -> None:
    content = TABLE_HEADER + "| 2 | 2026-09-18 | Old | branch A | — |\n" + "| 2 | 2026-09-20 | New | branch B | — |\n"
    rows = audit.parse_rows(content)
    lines = content.splitlines(keepends=True)

    _, cascades = fix.apply_renumbering(lines, rows, {4: 3})

    assert cascades == []


# ── Unit tests: cascade_cross_references ───────────────────────────────


def test_cascade_cross_references_noop_when_mapping_empty(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fix, "ROOT", tmp_path)
    assert fix.cascade_cross_references({}) == []


def test_cascade_cross_references_updates_matching_files(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_md = tmp_path / "AGENT.md"
    agent_md.write_text("Q1 resolved 2026-09-19 -> see Decision 2\n", encoding="utf-8")
    other_md = tmp_path / "docs" / "NOTES.md"
    other_md.parent.mkdir(parents=True)
    other_md.write_text("Decision 20 is unrelated and must not change.\n", encoding="utf-8")

    monkeypatch.setattr(fix, "ROOT", tmp_path)
    monkeypatch.setattr(fix, "DECISIONS_MD", tmp_path / "docs" / "decisions" / "DECISIONS.md")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="AGENT.md\ndocs/NOTES.md\n", stderr=""),
    )

    touched = fix.cascade_cross_references({2: 5})

    assert agent_md.read_text(encoding="utf-8") == "Q1 resolved 2026-09-19 -> see Decision 5\n"
    assert other_md.read_text(encoding="utf-8") == "Decision 20 is unrelated and must not change.\n"
    assert touched == [agent_md]


def test_cascade_cross_references_word_boundary_prevents_partial_number_match(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = tmp_path / "AGENT.md"
    doc.write_text("See Decision 20 for context.\n", encoding="utf-8")

    monkeypatch.setattr(fix, "ROOT", tmp_path)
    monkeypatch.setattr(fix, "DECISIONS_MD", tmp_path / "docs" / "decisions" / "DECISIONS.md")
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="AGENT.md\n", stderr="")
    )

    # Renumbering #2 must not accidentally touch "Decision 20".
    touched = fix.cascade_cross_references({2: 5})

    assert doc.read_text(encoding="utf-8") == "See Decision 20 for context.\n"
    assert touched == []


# ── Integration tests: real git repo ────────────────────────────────────


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True, env=env
    )


@pytest.fixture
def _git_repo(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """A real, empty git repo at ``tmp_path`` wired as fix_decisions.ROOT.

    Returns a ``commit(rel_path, content, date)`` helper that writes a file
    and commits it with a fixed author/committer date (``YYYY-MM-DDTHH:MM:SS``),
    so tests can control chronological order exactly like real branches do.
    """
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")

    def commit(rel_path: str, content: str, date: str) -> None:
        path = tmp_path / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        _git(tmp_path, "add", rel_path)
        env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        _git(tmp_path, "commit", "-q", "-m", f"commit {rel_path} @ {date}", env=env)

    monkeypatch.setattr(fix, "ROOT", tmp_path)
    monkeypatch.setattr(fix, "DECISIONS_MD", tmp_path / "docs" / "decisions" / "DECISIONS.md")
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "DECISIONS_MD", tmp_path / "docs" / "decisions" / "DECISIONS.md")

    return commit


def test_two_branch_merge_keeps_true_earliest_author(_git_repo) -> None:
    commit = _git_repo
    base = TABLE_HEADER + "| 1 | 2026-09-01 | Initialized via Cradle wizard | First entry | — |\n"
    commit("docs/decisions/DECISIONS.md", base, "2026-09-01T10:00:00")

    # Branch A's row, decided (committed) first...
    branch_a = base + "| 2 | 2026-09-18 | Use per-user fabric | branch A | — |\n"
    commit("docs/decisions/DECISIONS.md", branch_a, "2026-09-18T09:00:00")

    # ...then branch B's row gets appended on top (simulating a merge where
    # branch B's independently-authored row is the one that arrives second),
    # authored later.
    merged = branch_a + "| 2 | 2026-09-20 | Use JWT auth | branch B | — |\n"
    commit("docs/decisions/DECISIONS.md", merged, "2026-09-20T09:00:00")

    assert fix.main() == 0
    rows = audit.parse_rows(fix.DECISIONS_MD.read_text(encoding="utf-8"))
    by_decision = {r.decision: r.number for r in rows}
    assert by_decision["Use per-user fabric"] == 2  # earliest keeps it
    assert by_decision["Use JWT auth"] == 3  # later row bumped


def test_uncommitted_duplicate_row_is_treated_as_most_recent(_git_repo) -> None:
    commit = _git_repo
    base = TABLE_HEADER + "| 1 | 2026-09-01 | Init | First entry | — |\n"
    commit("docs/decisions/DECISIONS.md", base, "2026-09-01T10:00:00")
    committed = base + "| 2 | 2026-09-18 | Committed decision | c | — |\n"
    commit("docs/decisions/DECISIONS.md", committed, "2026-09-18T09:00:00")

    # An uncommitted duplicate, still sitting in the working tree.
    uncommitted = committed + "| 2 | 2026-09-19 | Uncommitted decision | u | — |\n"
    fix.DECISIONS_MD.write_text(uncommitted, encoding="utf-8")

    assert fix.main() == 0
    rows = audit.parse_rows(fix.DECISIONS_MD.read_text(encoding="utf-8"))
    by_decision = {r.decision: r.number for r in rows}
    assert by_decision["Committed decision"] == 2  # real commit beats "now"
    assert by_decision["Uncommitted decision"] == 3


def test_main_is_a_noop_second_time(_git_repo, capsys) -> None:
    commit = _git_repo
    base = TABLE_HEADER + "| 1 | 2026-09-01 | Init | First entry | — |\n"
    commit("docs/decisions/DECISIONS.md", base, "2026-09-01T10:00:00")
    a = base + "| 2 | 2026-09-18 | A | a | — |\n"
    commit("docs/decisions/DECISIONS.md", a, "2026-09-18T09:00:00")
    both = a + "| 2 | 2026-09-20 | B | b | — |\n"
    commit("docs/decisions/DECISIONS.md", both, "2026-09-20T09:00:00")

    assert fix.main() == 0
    capsys.readouterr()
    assert fix.main() == 0
    assert "already unique" in capsys.readouterr().out


def test_main_returns_2_when_decisions_md_missing(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fix, "DECISIONS_MD", tmp_path / "missing.md")
    assert fix.main() == 2


def test_cradle_flag_repairs_cradles_log_not_the_projects(tmp_path, monkeypatch) -> None:
    project = tmp_path / "DECISIONS.md"
    project.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(fix, "DECISIONS_MD", project)
    assert fix.main(["--cradle"]) == 2  # no Cradle log beside it: it looked there, not here
    assert project.read_text(encoding="utf-8") == "unchanged"
