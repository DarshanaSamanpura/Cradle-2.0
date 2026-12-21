"""docs/decisions/DECISIONS.md duplicate-number checker — and CRADLE-DECISIONS.md.

Two logs (CRADLE-DECISIONS.md #59): ``DECISIONS.md`` is the project's own,
``CRADLE-DECISIONS.md`` beside it is Cradle's, replaced wholesale on upgrade.
Each is numbered on its own, so each is checked on its own; the Cradle file is
checked when present (Cradle Core, and any project that has upgraded).

Root CLAUDE.md's decisions-log rule assigns each new entry "Number = next
available." That's fine on a single branch, but when two or more people
work in parallel and each append a row before seeing the other's, both can
independently compute the same "next available" number — a real content
collision, not a formatting nit, since every cross-reference into this log
(the Supersedes column, AGENT.md §14's "-> see Decision N" migration
cross-refs, luthen-analyst's own references) assumes # is unique.

This script only detects the problem — it is deliberately mechanical, not
LLM-based: duplicate detection is exact table parsing plus integer
comparison, with no natural-language judgement involved, so a script is
strictly more reliable here than a model call (see root CLAUDE.md's
multilingual/LLM-preference rule, which is scoped to text *analysis*, not
structural bookkeeping like this).

Fixing a detected duplicate is a separate, deliberate step — see
``fix_decisions.py`` / ``make fix-decisions`` — not folded into this
script, so "did we spot a problem" and "did we rewrite the log" are never
the same command.

Run with ``make audit-decisions`` or directly:

    python backend/scripts/audit_decisions.py

Exit 0 = every "#" in the table is unique.
Exit 1 = two or more rows share the same "#" — printed to stdout.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
ROOT = BACKEND.parent

DECISIONS_MD = ROOT / "docs" / "decisions" / "DECISIONS.md"
#: Cradle's own log, beside the project's.
CRADLE_NAME = "CRADLE-DECISIONS.md"


def cradle_log() -> Path:
    """Cradle's log, beside whichever project log is in use."""
    return DECISIONS_MD.with_name(CRADLE_NAME)

# A decision row: "| 1 | 2026-09-16 | Some decision | Some rationale | - |".
# The leading integer is what makes this a decision row rather than the
# header ("| # | Date | ... |") or the separator ("|---|---|...|") — neither
# of those has a bare integer as their first cell, so this regex alone is
# enough to distinguish real rows without special-casing header/separator.
_ROW_RE = re.compile(
    r"^\|\s*(?P<number>\d+)\s*\|\s*(?P<date>[^|]*)\|\s*(?P<decision>[^|]*)\|"
    r"\s*(?P<rationale>[^|]*)\|\s*(?P<supersedes>[^|]*)\|\s*$"
)


@dataclass(frozen=True)
class DecisionRow:
    """One parsed row of docs/decisions/DECISIONS.md's table.

    ``line_no`` is 1-indexed, matching what ``git blame -L`` expects and
    what an editor/dev would see — used by fix_decisions.py to look up
    each row's introducing commit.
    """

    number: int
    date: str
    decision: str
    rationale: str
    supersedes: str
    line_no: int


def parse_rows(content: str) -> list[DecisionRow]:
    """Every decision row in a DECISIONS.md-shaped table, in file order."""
    rows = []
    for line_no, line in enumerate(content.splitlines(), start=1):
        m = _ROW_RE.match(line)
        if m is None:
            continue
        rows.append(
            DecisionRow(
                number=int(m.group("number")),
                date=m.group("date").strip(),
                decision=m.group("decision").strip(),
                rationale=m.group("rationale").strip(),
                supersedes=m.group("supersedes").strip(),
                line_no=line_no,
            )
        )
    return rows


def find_duplicate_numbers(rows: list[DecisionRow]) -> dict[int, list[DecisionRow]]:
    """{number: [rows]} for every number claimed by 2+ rows, in file order."""
    by_number: dict[int, list[DecisionRow]] = {}
    for row in rows:
        by_number.setdefault(row.number, []).append(row)
    return {number: group for number, group in by_number.items() if len(group) > 1}


def main() -> int:
    if not DECISIONS_MD.exists():
        print(f"Missing decisions log: {DECISIONS_MD}", file=sys.stderr)
        return 2
    results = [_audit(DECISIONS_MD, "make fix-decisions")]
    if cradle_log().exists():
        results.append(_audit(cradle_log(), "python backend/scripts/fix_decisions.py --cradle"))
    return max(results)


def _audit(path: Path, fix_command: str) -> int:
    content = path.read_text(encoding="utf-8")
    rows = parse_rows(content)
    duplicates = find_duplicate_numbers(rows)
    name = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path

    if not duplicates:
        print(f"{name}: every decision number is unique.")
        return 0

    print(
        f"{name} has {len(duplicates)} duplicated decision "
        "number(s) — almost always two branches independently picking the same "
        "'next available' number before merging:\n"
    )
    for number, group in sorted(duplicates.items()):
        print(f"  # {number} claimed by {len(group)} rows:")
        for row in group:
            print(f"    line {row.line_no}: {row.decision!r}")
    print(
        f"\nRun `{fix_command}` to renumber the losing row(s) using each row's "
        "actual git-blame commit date (earliest keeps the number), and cascade the "
        "rename into this file's own Supersedes column and any 'Decision N' "
        "cross-reference elsewhere in the repo."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
