"""Renumber duplicate docs/decisions/DECISIONS.md entries after a merge.

Companion to ``audit_decisions.py`` / ``make audit-decisions``, which only
*detects* a duplicate "#": this script actually rewrites the log. Kept as
its own command rather than an ``--fix`` flag on the checker, so "check"
and "rewrite the decisions log" are never accidentally the same
invocation.

Mechanism (mechanical, not LLM-based — see audit_decisions.py's module
docstring for why): for every "#" claimed by 2+ rows, look up each row's
*actual* introducing commit via ``git blame`` on its exact line. The row
whose commit has the earliest author date keeps the number — it was
genuinely decided first. Every other row in that group is reassigned the
next free number above the table's current maximum, in the same
chronological order (earliest-of-the-losers gets the smallest new number),
so relative ordering survives the renumbering.

Renumbering a colliding row is a bookkeeping repair, not the "never edit
an existing row" content edit that rule protects against (the Decision/
Rationale text is untouched) — see docs/decisions/DECISIONS.md's own
header note and root CLAUDE.md's decisions-log rule.

Every rename is then cascaded to the two places a decision number is
referenced:
  1. DECISIONS.md's own Supersedes column, when it points at a renumbered row.
  2. Any "Decision N" cross-reference in another tracked *.md file (e.g. an
     AGENT.md "-> see Decision N" migration note).

Changes are left unstaged for review, same as every other fix in this
repo — this script never runs ``git add``/``git commit``.

Run with ``make fix-decisions`` or directly:

    python backend/scripts/fix_decisions.py

Exit 0 = no duplicates found (no-op), or duplicates found and fixed.
Exit 1 = DECISIONS.md itself has no git history at all (e.g. this repo has
         zero commits, or the file was never added to git) and a
         collision's chronological order can't be determined automatically
         — printed to stdout; resolve that row by hand. Note this is NOT
         triggered by an individual row simply being uncommitted — git
         blame handles that gracefully on its own (a "Not Committed Yet"
         line gets the current time as its author-time, which correctly
         sorts it as the most recent entry in a collision).
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from scripts.audit_decisions import (
    CRADLE_NAME,
    DECISIONS_MD,
    ROOT,
    DecisionRow,
    find_duplicate_numbers,
    parse_rows,
)


@dataclass(frozen=True)
class Blame:
    commit: str
    author_time: int


def blame_line(path: Path, line_no: int) -> Blame | None:
    """The commit + author-time that introduced ``path``'s ``line_no``.

    Returns ``None`` if git has no usable history for that line (untracked
    file, or no ``author-time`` in the porcelain output) — the caller
    treats this as "can't order automatically" rather than guessing.
    """
    try:
        result = subprocess.run(
            ["git", "blame", "--porcelain", "-L", f"{line_no},{line_no}", "--", str(path)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None

    lines = result.stdout.splitlines()
    if not lines:
        return None
    commit = lines[0].split()[0]
    for line in lines:
        if line.startswith("author-time "):
            return Blame(commit=commit, author_time=int(line.split(" ", 1)[1]))
    return None


def plan_renumbering(
    duplicates: dict[int, list[DecisionRow]], all_numbers: set[int]
) -> tuple[dict[int, int], list[str]]:
    """Decide old->new number for every losing row, keyed by line number.

    Keyed by ``line_no`` rather than ``row.number``: every row in a group
    shares the same original number, so a number-keyed map can only ever
    record one loser per group — wrong the moment 3+ rows collide on the
    same "#". ``all_numbers`` is every number currently in the table
    (winners and losers, across every group) — new numbers start above its
    max, so a freshly assigned number can never collide with an existing
    one or with another group's freshly assigned number.

    Returns ``(line_no -> new_number, unresolved_messages)``. A group with
    a row that can't be blamed at all is skipped entirely (left for a
    human to resolve by hand) and reported in ``unresolved_messages`` —
    silently guessing an order would be worse than refusing.
    """
    line_to_new_number: dict[int, int] = {}
    unresolved: list[str] = []
    next_number = max(all_numbers, default=0) + 1

    for number, group in sorted(duplicates.items()):
        blamed = [(row, blame_line(DECISIONS_MD, row.line_no)) for row in group]
        missing = [row for row, blame in blamed if blame is None]
        if missing:
            unresolved.append(
                f"# {number}: line {missing[0].line_no} has no git history to blame at "
                "all (DECISIONS.md itself was never committed, or this repo has zero "
                "commits) — resolve this collision by hand."
            )
            continue

        blamed_ok: list[tuple[DecisionRow, Blame]] = [
            (row, blame) for row, blame in blamed if blame is not None
        ]
        ordered = sorted(blamed_ok, key=lambda pair: pair[1].author_time)
        for row, _blame in ordered[1:]:  # ordered[0] (earliest) keeps `number`
            line_to_new_number[row.line_no] = next_number
            next_number += 1

    return line_to_new_number, unresolved


def apply_renumbering(
    lines: list[str], rows: list[DecisionRow], line_to_new_number: dict[int, int]
) -> tuple[str, list[tuple[int, int, int]]]:
    """Rewrite ``lines`` in place: bump each renumbered row's own "#" cell,
    then cascade into any *other* row's Supersedes cell that pointed at a
    number now claimed by a different row. Returns the rejoined content
    plus every Supersedes cascade applied, as ``(line_no, old_number,
    new_number)`` — a row referencing a number that was, at the time it
    was written, shared by two rows is inherently ambiguous about which
    one it meant; the caller surfaces these for the dev to double-check
    rather than treating them as unambiguously correct.
    """
    line_no_to_row = {row.line_no: row for row in rows}

    # 1. Each renumbered row's own "#" cell (always the first column) —
    # anchored at line start, so it can't touch anything else on the line.
    for line_no, new_number in line_to_new_number.items():
        old_number = line_no_to_row[line_no].number
        lines[line_no - 1] = re.sub(
            rf"^\|\s*{old_number}\s*\|", f"| {new_number} |", lines[line_no - 1], count=1
        )

    # 2. Any row's Supersedes cell (always the last column, matched via a
    # lookahead so the line's trailing newline is never consumed/dropped)
    # that pointed at a decision moved in step 1 — a different row from the
    # one that moved, and independent of it.
    moved = {line_no_to_row[line_no].number: new for line_no, new in line_to_new_number.items()}
    supersedes_cascades: list[tuple[int, int, int]] = []
    for row in rows:
        if row.supersedes.isdigit() and int(row.supersedes) in moved:
            old_number = int(row.supersedes)
            new_number = moved[old_number]
            lines[row.line_no - 1] = re.sub(
                rf"\|\s*{old_number}\s*\|(?=\s*$)",
                f"| {new_number} |",
                lines[row.line_no - 1],
                count=1,
            )
            supersedes_cascades.append((row.line_no, old_number, new_number))

    return "".join(lines), supersedes_cascades


def cascade_cross_references(mapping: dict[int, int]) -> list[Path]:
    """Update every "Decision N" cross-reference in tracked *.md files.

    Only touches N when immediately preceded by the literal word
    "Decision" (matching how root CLAUDE.md/AGENT.md always write it), so
    an unrelated number elsewhere in a doc is never touched. Safe against
    chained replacements: every new number is strictly greater than any
    old number being remapped in this run (see ``plan_renumbering``), so
    replacing "Decision 14" -> "Decision 22" can never later be re-matched
    by another rule in the same pass.
    """
    if not mapping:
        return []

    result = subprocess.run(
        ["git", "ls-files", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    touched: list[Path] = []
    for rel_path in result.stdout.splitlines():
        path = ROOT / rel_path
        if path == DECISIONS_MD:
            continue  # handled directly by apply_renumbering's Supersedes pass
        text = path.read_text(encoding="utf-8")
        new_text = text
        for old_number, new_number in mapping.items():
            new_text = re.sub(rf"\bDecision {old_number}\b", f"Decision {new_number}", new_text)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            touched.append(path)
    return touched


def main(argv: list[str] | None = None) -> int:
    """Repair the project's log — or, with ``--cradle``, Cradle's own (Cradle Core
    maintainers only; in a project that file is replaced on upgrade, never edited)."""
    global DECISIONS_MD  # noqa: PLW0603 — one script run repairs one file
    if "--cradle" in (sys.argv[1:] if argv is None else argv):
        DECISIONS_MD = DECISIONS_MD.with_name(CRADLE_NAME)
    if not DECISIONS_MD.exists():
        print(f"Missing decisions log: {DECISIONS_MD}", file=sys.stderr)
        return 2

    content = DECISIONS_MD.read_text(encoding="utf-8")
    rows = parse_rows(content)
    duplicates = find_duplicate_numbers(rows)

    if not duplicates:
        print(f"{DECISIONS_MD.relative_to(ROOT)}: every decision number is already unique.")
        return 0

    all_numbers = {row.number for row in rows}
    line_to_new_number, unresolved = plan_renumbering(duplicates, all_numbers)

    if unresolved:
        print("Could not fully resolve every duplicate:\n")
        for message in unresolved:
            print(f"  ✗ {message}")
        if not line_to_new_number:
            return 1
        print()

    lines = content.splitlines(keepends=True)
    new_content, supersedes_cascades = apply_renumbering(lines, rows, line_to_new_number)
    DECISIONS_MD.write_text(new_content, encoding="utf-8")

    line_no_to_row = {row.line_no: row for row in rows}
    mapping = {line_no_to_row[line_no].number: new for line_no, new in line_to_new_number.items()}
    touched = cascade_cross_references(mapping)

    print(f"Renumbered {len(line_to_new_number)} row(s) in {DECISIONS_MD.relative_to(ROOT)}:\n")
    for line_no, new_number in sorted(line_to_new_number.items()):
        row = line_no_to_row[line_no]
        print(f"  line {line_no}: # {row.number} -> # {new_number} ({row.decision!r})")
    if touched:
        print("\nCascaded 'Decision N' cross-references in:")
        for path in touched:
            print(f"  {path.relative_to(ROOT)}")
    if supersedes_cascades:
        print(
            "\nAlso updated these Supersedes cells (old # -> new #). If any of these "
            "was written back when both rows still shared the old number, double-check "
            "it actually meant the row that moved, not the one that kept the number:"
        )
        for line_no, old_number, new_number in supersedes_cascades:
            print(f"  line {line_no}: Supersedes {old_number} -> {new_number}")
    print("\nChanges are unstaged — review with `git diff` before committing.")
    return 1 if unresolved else 0


if __name__ == "__main__":
    sys.exit(main())
