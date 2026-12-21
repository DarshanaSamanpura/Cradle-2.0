#!/usr/bin/env python3
"""Report this Cradle project's DEVELOPMENT_PLAN.md status to Luthen HQ.

    THIS FILE IS COPIED INTO EVERY CRADLE PROJECT.
    The canonical copy lives in the Luthen HQ repo at backend/scripts/hq_report.py.
    Do not edit a copy in place — edit the canonical one and let the copies
    pull it with `python hq_report.py --update`.

Usage
-----
    python hq_report.py              # parse the plan and sync
    python hq_report.py --strict     # exit non-zero on failure (use in CI)
    python hq_report.py --dry-run    # print the payload, send nothing
    python hq_report.py --update     # fetch the current canonical copy and self-rewrite
    python hq_report.py --plan docs/plans/phase-7.md   # report a specific plan

Configuration — two variables, from the environment or a local .env:

    LUTHEN_HQ_URL   optional, defaults to https://hq.luthen.ai
    LUTHEN_HQ_KEY   the per-project key issued from Luthen HQ's admin Projects page

**A repo with no key set is a clean skip, not an error.** Onboarding is opt-in
per project, so this script must be harmless in a repo that has never been
registered.

Design constraints, and why
---------------------------
* **Standard library only.** No httpx, no requests, no yaml. This file is dropped
  into repos whose virtualenvs we do not control, so "copy one file" has to
  actually mean one file.
* **Never break the developer's workflow.** Reporting is a side-effect of the
  build, not a gate on it. Parse failures, network failures and HQ outages all
  warn and exit 0. Only `--strict` (CI) exits non-zero. The exception is
  `--update`: the developer asked for it explicitly, so any failure exits 1.
* **A plan that doesn't match the template never invents `plan`/`tasks`.** It
  produces a precise error naming the line, and that error rides the payload
  as `plan_error` instead of `plan`/`tasks` — reporting garbage is worse than
  reporting nothing, but the error itself, and everything else in the
  payload, is still worth sending (Decision #139).
* **The plan+tasks sync and the AGENT.md timeline sync are independent
  (Decision #108, #139).** A repo with no `DEVELOPMENT_PLAN.md`, or one that
  exists but fails to parse, still syncs its §13/§14 timeline if `AGENT.md`
  has one — neither the absence nor the brokenness of one section may ever
  suppress the other.

Wire contract: docs/DT-CONTRACT.md in the Luthen HQ repo. See AGENT.md §16 DT
and Decision #78.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

# Bumped when this script changes. Luthen HQ compares it to the version it ships
# and warns when a copy is behind — the whole mitigation for N drifting copies.
CLIENT_VERSION = "1.9.2"
CONTRACT_VERSION = 1

DEFAULT_HQ_URL = "https://hq.luthen.ai"
DEFAULT_PLAN = "DEVELOPMENT_PLAN.md"
AGENT_MD_FILE = "AGENT.md"
# cradle-core v1.9.0+ keeps the decisions log here; AGENT.md §13 is then only a
# pointer stub. Older / forked repos still keep the table inline in §13.
DECISIONS_MD_FILE = "docs/decisions/DECISIONS.md"
TIMEOUT_SECONDS = 20
RETRIES = 3
MAX_TIMELINE_ENTRIES_PER_KIND = 500
# HQ's cap on the *decompressed* sync body (``delivery.MAX_BODY_BYTES`` in
# luthen-hq -- change both together). A BRD snapshot that would push the payload
# past it is not sent (``brd_snapshot_error`` says so instead): the sync must
# never fail, or grow unboundedly, because one AGENT.md is enormous.
MAX_PAYLOAD_BYTES = 8_000_000
# The AGENT.md sections a *client* may read in the requirements history they see
# in Luthen Analyst: the business content -- identity, purpose, users, domain,
# capabilities, interfaces, data ownership, compliance, integrations, roadmap.
# Everything else (memory model, architecture, the decisions log, open
# questions, anti-patterns, anything numbered past 15, the Client requests
# register, tooling sections) is stored by HQ but never shown. Lives here, in
# the canonical script, so cradle-core owns it and ``make hq-update`` ships a
# change to every project at once. Keys are the section numbers of
# ``## N. Title`` headings.
CLIENT_VISIBLE_SECTIONS = frozenset({"1", "2", "3", "4", "5", "8", "9", "10", "11", "12"})

# The 🔴/🟡/🟢/⚪ vocabulary every Cradle plan uses, plus the CLAUDE.md text
# fallbacks, normalised to the wire values. The client maps; Luthen HQ only ever
# stores normalised values (docs/DT-CONTRACT.md §3.1).
MARKERS = {
    "🔴": "todo", "[OPEN]": "todo", "todo": "todo",
    "🟡": "in_progress", "[WIP]": "in_progress",
    "🟢": "done", "[LOCKED]": "done", "done": "done",
    "⚪": "deferred", "deferred": "deferred",
}

# Real Cradle plan headings vary more than the template suggests. All of these
# are genuine examples (backend/tests/fixtures/plans/ keeps one of each kind):
#   "# Luthen HQ Development Plan — Phase 8: Delivery Tracking (DT)"
#   "# Leave Buddy Development Plan — Phase 2 (Employee management / admin)"
#   "# DEVELOPMENT_PLAN.md — Expansion (Phase 6+) — Luthen HQ company OS"
#   "# Luthen HQ Development Plan — Org chart (§18)"          <- no phase number
# So the phase number is optional and is extracted wherever it appears, while
# the title is whatever remains after the "... Development Plan —" preamble.
_H1 = re.compile(r"^#\s+(.*\S)\s*$")
_H1_PHASE_NUM = re.compile(r"\bPhase\s+(\d+)", re.I)
_H1_TITLE_SPLIT = re.compile(r"^.*?(?:Development Plan|DEVELOPMENT_PLAN\.md)\s*[—\-–:]\s*", re.I)
# "## Major Task 2: Title" and "## Major Task 2 (A1): Title" are both real —
# the parenthetical is a batch label some phases use. It is folded into the title
# rather than dropped, because it is how the team refers to that task.
_MAJOR = re.compile(r"^##\s+Major Task\s+(\d+)\s*(\([^)]*\))?\s*:\s*(.+?)\s*$", re.I)
_SUBTASK = re.compile(r"^-\s+(\d+\.\d+)\s+(\S+)\s*(.*)$")
_FIELD = re.compile(r"^\*\*(Goal|Status)\:\*\*\s*(.*)$", re.I)
_HEADING = re.compile(r"^#{2,4}\s+(.*?)\s*$")
# CLAUDE.md mandates this exact trailer on every major-task commit, which is what
# makes per-task git attribution reliable rather than guesswork.
_TRAILER = re.compile(r"Major task\s+(\d+)\s+done per DEVELOPMENT_PLAN\.md", re.I)
# A plan task that implements a Client Request names it the way cradle-core's
# docs/reference/CLIENT-REQUESTS.md already prescribes: in the Major Task
# heading's parenthetical, ``## Major Task 2 (CR-004): Title`` or
# ``(A1, CR-003)`` (folded into the task title by the parser), and as a
# bracketed ``[CR-004]`` on a sub-task. Either form, anywhere in a task's
# title / goal / done-when, counts; a code glued to other word characters
# (``XCR-004``) does not.
_CR_TAG = re.compile(r"(?<![\w-])\[?(CR-\d{3,})\]?(?![\w-])")


class PlanError(Exception):
    """The plan does not match the CLAUDE.md-mandated template."""


# ── Config ──────────────────────────────────────────────────────────


def load_env(root: Path) -> None:
    """Merge a local .env into os.environ without overriding real env vars.

    Deliberately minimal: KEY=VALUE, '#' comments, optional surrounding quotes.
    A full dotenv parser would be a dependency, and this file cannot have one.
    """
    for candidate in (root / ".env", root / "backend" / ".env"):
        if not candidate.is_file():
            continue
        for raw in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def repo_root(start: Path | None = None) -> Path:
    """Git top level, falling back to the script's parent tree."""
    start = start or Path.cwd()
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(start), capture_output=True, timeout=10,
            encoding="utf-8", errors="replace",
        )
        if out.returncode == 0 and out.stdout and out.stdout.strip():
            return Path(out.stdout.strip())
    except Exception:
        pass
    return start


# ── Plan parsing ────────────────────────────────────────────────────


def _marker_to_status(token: str, line_no: int, context: str) -> str:
    status = MARKERS.get(token.strip())
    if status is None:
        raise PlanError(
            f"line {line_no}: {context} has an unrecognised status marker "
            f"{token!r} — expected one of 🔴 🟡 🟢 ⚪"
        )
    return status


def parse_plan(text: str, *, plan_path: str = DEFAULT_PLAN) -> dict:
    """Parse a Cradle DEVELOPMENT_PLAN.md into the DT wire shape.

    Returns ``{"plan": {...}, "tasks": [...]}``. Raises ``PlanError`` with a
    line number on anything that doesn't match the template — a strict parser
    with a precise message beats a lenient one that silently reports nonsense.

    Strictness is applied where it buys something (status markers, sub-task
    numbering) and withheld where real plans legitimately vary (the H1). The
    scope key is ``plan_path``, not the phase number, so a plan with no phase
    number in its heading is perfectly reportable.
    """
    lines = text.splitlines()

    phase_number = None
    plan_title = None
    for line in lines:
        m = _H1.match(line)
        if not m:
            continue
        heading = m.group(1)
        num = _H1_PHASE_NUM.search(heading)
        phase_number = int(num.group(1)) if num else None
        plan_title = _H1_TITLE_SPLIT.sub("", heading).strip() or heading.strip()
        break
    if plan_title is None:
        raise PlanError("no '# ...' heading found — is this a Cradle development plan?")

    tasks: list[dict] = []
    current: dict | None = None
    section: str | None = None
    pending: list[str] = []          # continuation lines of the field being read
    pending_target: str | None = None

    def flush() -> None:
        nonlocal pending, pending_target
        if current is not None and pending_target and pending:
            current[pending_target] = " ".join(p.strip() for p in pending).strip() or None
        pending, pending_target = [], None

    for i, raw in enumerate(lines, 1):
        line = raw.rstrip()

        major = _MAJOR.match(line)
        if major:
            flush()
            label = (major.group(2) or "").strip()
            current = {
                "external_ref": major.group(1),
                "title": f"{label} {major.group(3).strip()}".strip() if label else major.group(3).strip(),
                "status": "todo",
                "goal": None,
                "done_when": None,
            }
            tasks.append(current)
            section = None
            continue

        if current is None:
            continue  # everything before Major Task 1 is prose

        # A horizontal rule closes the current major-task block. Without this the
        # "---" separating tasks gets swallowed as the tail of "Done when".
        stripped = line.strip()
        if len(stripped) >= 3 and set(stripped) <= {"-", "*", "_"}:
            flush()
            section = None
            continue

        heading = _HEADING.match(line)
        if heading and not major:
            flush()
            section = heading.group(1).strip().lower()
            continue

        field = _FIELD.match(line)
        if field:
            flush()
            name, value = field.group(1).lower(), field.group(2).strip()
            if name == "status":
                token = value.split()[0] if value else ""
                current["status"] = _marker_to_status(
                    token, i, f"major task {current['external_ref']}"
                )
            else:
                current["goal"] = value or None
                pending_target, pending = "goal", ([value] if value else [])
            continue

        sub = _SUBTASK.match(line)
        if sub and section and section.startswith("sub-task"):
            flush()
            ref, token, rest = sub.group(1), sub.group(2), sub.group(3)
            major_ref = ref.split(".")[0]
            if major_ref != current["external_ref"]:
                raise PlanError(
                    f"line {i}: sub-task {ref} sits under Major Task "
                    f"{current['external_ref']} — the numbering must match"
                )
            tasks.append({
                "external_ref": ref,
                "title": rest.strip() or ref,
                "status": _marker_to_status(token, i, f"sub-task {ref}"),
                "goal": None,
                "done_when": None,
            })
            pending_target, pending = None, []
            continue

        if section == "done when" and line.strip():
            if pending_target != "done_when":
                pending_target, pending = "done_when", []
            pending.append(line)
            continue

        if pending_target == "goal" and line.strip() and not line.startswith(("-", "*", "#", "|")):
            pending.append(line)
            continue

        if not line.strip():
            flush()

    flush()

    if not tasks:
        raise PlanError("no '## Major Task N: ...' sections found — nothing to report")

    # Which Client Requests each task implements (B1, DT-CONTRACT.md §3.2):
    # tagged on the task itself, so the link lives in git with the plan.
    for task in tasks:
        blob = " ".join(str(task.get(k) or "") for k in ("title", "goal", "done_when"))
        task["cr_refs"] = sorted(set(_CR_TAG.findall(blob)))

    return {
        "plan": {"plan_path": plan_path, "number": phase_number, "title": plan_title},
        "tasks": tasks,
    }


# ── AGENT.md timeline parsing (DT9, Decision #86) ───────────────────
#
# Supplementary to the plan sync above. parse_plan refuses to invent
# `plan`/`tasks` on any deviation from the template — the plan sync is this
# script's load-bearing feature, so a strict parser beats a lenient one that
# reports nonsense — but that refusal no longer costs the timeline sync too
# (Decision #139): a project's AGENT.md §13/§14 history is independent
# metadata layered on top, and a parse problem in *either half* must never
# cost the other its sync — see docs/DT-CONTRACT.md §3.2
# and §6 for the exact contract this implements.

_SECTION_HEADING = {
    "decisions": re.compile(r"^#{1,3}\s*13\.?\s*Decisions log", re.I),
    "open_questions": re.compile(r"^#{1,3}\s*14\.?\s*Open questions", re.I),
    # Client Requests (CR-SYSTEM-ARCHITECTURE.md §6.1) -- an unnumbered,
    # last H2, unlike §13/§14 which are numbered `##`/`###`/`####`.
    "client_requests": re.compile(r"^##\s*Client requests\s*$", re.I),
}
_ANY_H2 = re.compile(r"^##\s+\S")

# Client Requests register cell grammar (CR-SYSTEM-ARCHITECTURE.md §6.1).
_CR_CELL_RE = re.compile(r"^\[(CR-\d{3,})\]$")
_CR_STATE_RE = re.compile(
    r"^(🔴|🟡|🟢|⚪|⚫) "
    r"(received|clarifying|accepted|partial|done|deferred|rejected|withdrawn|superseded|absorbed)"
    r"(?: (\d{4}-\d{2}-\d{2}))?(?: → (.+))?$"
)
_CR_SECTION_RE = re.compile(r"^§(\d+)(?: (🔴|🟡|🟢|⚪))?$")
# Path-traversal guard for --pull-crs (section 14 of the security checklist).
_CR_FILENAME_RE = re.compile(r"^CR-\d{3,}-[a-z0-9-]{1,40}\.md$")


def _split_row(line: str) -> list[str] | None:
    """Split one markdown table row into its cells, or None if it isn't one.

    A plain ``str.split("|")`` breaks on real AGENT.md content two different
    ways: a literal "|" is sometimes properly escaped as "\\|" (e.g.
    ``"'cradle' \\| 'normal'"``), but just as often it appears unescaped
    *inside inline code* (e.g. `` `/leave?tab=overview|apply|history|manual` ``
    — a route-alternation string nobody thought to escape, since GFM's "pipes
    inside backticks still need escaping" rule is a near-universal blind spot
    for anyone hand-writing these tables). So this walks the line character by
    character rather than regex-splitting: a "|" only delimits a cell when it
    is neither backslash-escaped nor inside a backtick span.

    Returns the *inner* cells only (the leading/trailing empty cells outside
    the row's own bounding "|"s are dropped), stripped.
    """
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return None

    cells: list[str] = []
    current: list[str] = []
    in_code = False
    i, n = 0, len(stripped)
    while i < n:
        ch = stripped[i]
        if ch == "\\" and i + 1 < n and stripped[i + 1] == "|":
            current.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
            current.append(ch)
            i += 1
            continue
        if ch == "|" and not in_code:
            cells.append("".join(current))
            current = []
            i += 1
            continue
        current.append(ch)
        i += 1
    cells.append("".join(current))

    if len(cells) < 3 or cells[0].strip() or cells[-1].strip():
        return None
    return [c.strip() for c in cells[1:-1]]


def _strip_full_bold(s: str) -> str:
    """Strip a cell's wrapping ``**bold**`` markdown, when the *whole* cell
    is bold -- this repo's own AGENT.md always bolds a decision's title
    (``**Second decision**``), but ``ProjectTimeline.tsx`` renders the
    parsed title as plain React text, never through a markdown renderer, so
    an unstripped title shows literal asterisks to real users. Only a
    full-cell wrap is stripped (not `**foo** bar`) — titles are never
    partially bolded in this convention."""
    s = s.strip()
    if s.startswith("**") and s.endswith("**") and len(s) > 4:
        return s[2:-2].strip()
    return s


def _is_separator_row(cells: list[str]) -> bool:
    """True for a markdown table's ``|---|---|`` alignment row."""
    return all(not c or set(c) <= {"-", ":"} for c in cells)


def _extract_table_rows(lines: list[str], heading_re: re.Pattern) -> list[str] | None:
    """Raw (unparsed) pipe-table row lines under the first heading matching
    ``heading_re``, stopping at the next ``##`` heading. None if the heading
    itself isn't found anywhere in the document."""
    start = None
    for i, line in enumerate(lines):
        if heading_re.match(line.strip()):
            start = i + 1
            break
    if start is None:
        return None
    rows: list[str] = []
    for line in lines[start:]:
        stripped = line.strip()
        if _ANY_H2.match(stripped):
            break
        if stripped.startswith("|"):
            rows.append(stripped)
    return rows


def _parse_decision_rows(rows: list[str]) -> list[dict] | None:
    """Parse raw decisions-table row lines (header and separator included)
    into decision dicts, or ``None`` if any row doesn't parse cleanly."""
    decisions: list[dict] = []
    for raw in rows:
        cells = _split_row(raw)
        if cells is None or len(cells) != 5:
            return None
        if _is_separator_row(cells) or cells[0].strip("# ") == "" or cells[0].strip() == "#":
            continue  # header or alignment row
        ref = cells[0].strip()
        if not ref.isdigit():
            return None
        date, title, rationale, supersedes = (c.strip() for c in cells[1:])
        title = _strip_full_bold(title)
        decisions.append({
            "ref": ref,
            "entry_date": date or None,
            "title": title or None,
            "rationale": rationale or None,
            "supersedes": None if supersedes in ("", "—", "-") else supersedes,
        })
    return decisions


def parse_decisions_log(text: str) -> list[dict] | None:
    """Parse AGENT.md's ``§13. Decisions log`` table.

    Returns a list of ``{"ref", "entry_date", "title", "rationale",
    "supersedes"}`` dicts (possibly empty, if the table genuinely has no data
    rows), or ``None`` if the heading is missing, the section holds no table
    at all (the cradle-core v1.9.0 pointer stub — the log lives in
    ``docs/decisions/DECISIONS.md`` there), or any row under it doesn't parse
    cleanly. ``[]`` would tell HQ "zero decisions" and wipe the project's
    timeline, so "unknown" must never be reported as empty. A partial read of
    an append-only history would be a silent gap, so this is all-or-nothing
    per section, same spirit as ``parse_plan`` but scoped to just this one
    table rather than the whole payload.
    """
    rows = _extract_table_rows(text.splitlines(), _SECTION_HEADING["decisions"])
    if not rows:  # heading missing (None) or a section with no table (stub)
        return None
    return _parse_decision_rows(rows)


_DECISIONS_MD_HEADER = ["#", "date", "decision", "rationale", "supersedes"]


def parse_decisions_md(text: str) -> list[dict] | None:
    """Parse ``docs/decisions/DECISIONS.md`` (cradle-core v1.9.0+).

    The file is an optional header blockquote followed by one 5-column pipe
    table (``| # | Date | Decision | Rationale | Supersedes |``) and an
    optional trailing ``---``. Rows are collected from the first matching
    header row until the first non-table line after the table body.

    Returns the same shape as ``parse_decisions_log``: ``None`` when there is
    no such table or any row is malformed, otherwise the list (possibly empty).
    """
    rows: list[str] = []
    in_table = False
    for line in text.splitlines():
        stripped = line.strip()
        if not in_table:
            cells = _split_row(stripped)
            if cells is not None and [c.lower() for c in cells] == _DECISIONS_MD_HEADER:
                in_table = True
                rows.append(stripped)
            continue
        if not stripped.startswith("|"):
            break
        rows.append(stripped)
    if not rows:
        return None
    return _parse_decision_rows(rows)


def parse_open_questions(text: str) -> list[dict] | None:
    """Parse AGENT.md's ``§14. Open questions`` table.

    Returns a list of ``{"ref", "question", "status", "blocking"}`` dicts
    (possibly empty), or ``None`` on a missing heading or any unparseable row
    — see ``parse_decisions_log`` for why this is all-or-nothing.
    """
    rows = _extract_table_rows(text.splitlines(), _SECTION_HEADING["open_questions"])
    if rows is None:
        return None

    questions: list[dict] = []
    for raw in rows:
        cells = _split_row(raw)
        if cells is None or len(cells) != 4:
            return None
        if _is_separator_row(cells) or cells[0].strip() == "#":
            continue  # header or alignment row
        ref = cells[0].strip()
        if not re.match(r"^Q\d+$", ref, re.I):
            return None
        question, status, blocking_text = (c.strip() for c in cells[1:])
        questions.append({
            "ref": ref,
            "question": question or None,
            "status": status or None,
            "blocking": blocking_text.strip().lower() == "yes",
        })
    return questions


def parse_client_requests(text: str) -> tuple[list[dict] | None, list[str]]:
    """Parse AGENT.md's unnumbered ``## Client requests`` register
    (CR-SYSTEM-ARCHITECTURE.md §6.1).

    Returns ``(rows, warnings)``. ``rows`` is ``None`` when the heading is
    missing (caller omits the key from the payload entirely) — never a
    warning, since most projects will never have a CR yet. When the heading
    is present, this is **row-level lenient**, unlike
    ``parse_decisions_log``/``parse_open_questions``'s all-or-nothing: one
    malformed row is skipped with a warning (prefixed ``"client requests row
    error:"`` so ``main()`` can promote it to a hard failure under
    ``--strict``), and every other well-formed row still syncs.
    """
    warnings: list[str] = []
    rows = _extract_table_rows(text.splitlines(), _SECTION_HEADING["client_requests"])
    if rows is None:
        return None, warnings

    out: list[dict] = []
    for raw in rows:
        cells = _split_row(raw)
        if cells is None or len(cells) != 6:
            warnings.append(f"client requests row error: expected 6 cells, got {raw!r}")
            continue
        if _is_separator_row(cells) or cells[0].strip() == "CR":
            continue  # header or alignment row

        cr_match = _CR_CELL_RE.match(cells[0].strip())
        if not cr_match:
            warnings.append(f"client requests row error: malformed CR cell {cells[0]!r}")
            continue
        cr_code = cr_match.group(1)

        state_match = _CR_STATE_RE.match(cells[3].strip())
        if not state_match:
            warnings.append(f"client requests row error: {cr_code} has a malformed State cell {cells[3]!r}")
            continue
        marker, state_word, state_date, state_ref = state_match.groups()

        sections_cell = cells[4].strip()
        sections: list[dict] = []
        malformed_sections = False
        if sections_cell:
            for part in sections_cell.split(", "):
                sec_match = _CR_SECTION_RE.match(part.strip())
                if not sec_match:
                    warnings.append(
                        f"client requests row error: {cr_code} has a malformed Sections cell {sections_cell!r}"
                    )
                    malformed_sections = True
                    break
                num, sec_marker = sec_match.groups()
                sections.append({"section": int(num), "marker": sec_marker})
        if malformed_sections:
            continue

        out.append({
            "cr_code": cr_code,
            "title": cells[1].strip() or None,
            "received": cells[2].strip() or None,
            "marker": marker,
            "state": state_word,
            "state_date": state_date,
            "state_ref": state_ref,
            "sections": sections,
            "delivery": cells[5].strip() or None,
        })
    return out, warnings


def attach_client_requests(root: Path, payload: dict) -> list[str]:
    """Attach the ``## Client requests`` register to ``payload`` when the
    heading is present (``attach_client_requests`` per
    CR-SYSTEM-ARCHITECTURE.md §6.1) -- silent skip on no ``AGENT.md``, same
    posture as ``attach_timeline``."""
    warnings: list[str] = []
    agent_md = root / AGENT_MD_FILE
    if not agent_md.is_file():
        return warnings
    try:
        text = agent_md.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        warnings.append(f"could not read {AGENT_MD_FILE}: {exc}")
        return warnings
    rows, row_warnings = parse_client_requests(text)
    warnings.extend(row_warnings)
    if rows is not None:
        payload["client_requests"] = rows
    return warnings


def local_cr_register_state(root: Path) -> dict[str, str]:
    """``cr_code -> state word`` from this repo's own ``AGENT.md`` register
    -- used by ``--pull-crs`` to decide whether a revision overwrite is still
    allowed (section 6.3 step 5)."""
    agent_md = root / AGENT_MD_FILE
    if not agent_md.is_file():
        return {}
    try:
        text = agent_md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    rows, _warnings = parse_client_requests(text)
    if rows is None:
        return {}
    return {r["cr_code"]: r["state"] for r in rows}


def _load_decisions(root: Path, agent_text: str | None) -> tuple[list[dict] | None, str, str | None]:
    """Resolve the decisions log: ``docs/decisions/DECISIONS.md`` when present,
    else the inline AGENT.md §13 table. Returns ``(decisions, source, warning)``
    where ``source`` names the file actually read (for warning texts) and
    ``decisions`` is ``None`` for "unknown — leave HQ's timeline untouched".
    """
    decisions_md = root / DECISIONS_MD_FILE
    if decisions_md.is_file():
        try:
            text = decisions_md.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return None, DECISIONS_MD_FILE, f"could not read {DECISIONS_MD_FILE}: {exc}"
        decisions = parse_decisions_md(text)
        if decisions is None:
            return None, DECISIONS_MD_FILE, (
                f"{DECISIONS_MD_FILE} decisions table missing or malformed — "
                "skipping the decisions timeline this sync"
            )
        return decisions, DECISIONS_MD_FILE, None

    if agent_text is None:
        return None, AGENT_MD_FILE, None

    decisions = parse_decisions_log(agent_text)
    if decisions is not None:
        return decisions, f"{AGENT_MD_FILE} §13", None
    if _extract_table_rows(agent_text.splitlines(), _SECTION_HEADING["decisions"]) == []:
        # Heading present, no table: the cradle-core v1.9.0 pointer stub, but
        # the file it points to is not here.
        return None, f"{AGENT_MD_FILE} §13", (
            f"{AGENT_MD_FILE} §13 Decisions log has no table and {DECISIONS_MD_FILE} "
            "does not exist — skipping the decisions timeline this sync"
        )
    return None, f"{AGENT_MD_FILE} §13", (
        f"{AGENT_MD_FILE} §13 Decisions log missing or malformed — "
        "skipping the decisions timeline this sync"
    )


def attach_timeline(root: Path, payload: dict) -> list[str]:
    """Attach ``decisions``/``open_questions`` to ``payload`` when they parse
    cleanly, and return warnings for anything that didn't. Never raises — a
    problem here must never block the plan+tasks sync already in ``payload``.

    Decisions come from ``docs/decisions/DECISIONS.md`` when it exists, else
    from AGENT.md §13 (see ``_load_decisions``). Open questions always come
    from AGENT.md §14.

    A repo with neither file is a silent skip, not a warning: most Cradle
    projects will never reach BRD-lock, and that is a normal, common state,
    not a misconfiguration worth nagging about on every sync.
    """
    warnings: list[str] = []
    agent_md = root / AGENT_MD_FILE
    text: str | None = None
    if agent_md.is_file():
        try:
            text = agent_md.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            warnings.append(f"could not read {AGENT_MD_FILE}: {exc}")
            return warnings
    elif not (root / DECISIONS_MD_FILE).is_file():
        return warnings

    decisions, source, warning = _load_decisions(root, text)
    if warning:
        warnings.append(warning)
    if decisions is not None:
        if len(decisions) > MAX_TIMELINE_ENTRIES_PER_KIND:
            warnings.append(
                f"{source} has {len(decisions)} decisions, over the "
                f"{MAX_TIMELINE_ENTRIES_PER_KIND} limit — skipping the decisions timeline this sync"
            )
        else:
            payload["decisions"] = decisions

    if text is None:
        return warnings

    open_questions = parse_open_questions(text)
    if open_questions is None:
        warnings.append(
            f"{AGENT_MD_FILE} §14 Open questions missing or malformed — "
            "skipping the open-questions timeline this sync"
        )
    elif len(open_questions) > MAX_TIMELINE_ENTRIES_PER_KIND:
        warnings.append(
            f"{AGENT_MD_FILE} §14 has {len(open_questions)} open questions, over the "
            f"{MAX_TIMELINE_ENTRIES_PER_KIND} limit — skipping the open-questions timeline this sync"
        )
    else:
        payload["open_questions"] = open_questions

    return warnings


CRADLE_CORE_VERSION_FILE = ".cradle-core-version"


def attach_cradle_core_version(root: Path, payload: dict) -> None:
    """Attach ``cradle_core_version`` (Phase 9a MT2/§14 Q11, AGENT.md §19).

    Resolution order, first match wins:

    1. ``CRADLE_CORE_VERSION`` env var — an override for CI or a one-off,
       never committed.
    2. ``.cradle-core-version`` at the repo root — one line, just the
       version (``1.4.0``). This is the primary path: committed, so bumping
       it after applying a patch shows up in the PR like any other change,
       unlike a gitignored ``.env`` value that leaves no trail and doesn't
       survive a fresh clone.

    Omitted entirely when neither is present — never invents a value.
    """
    version = os.environ.get("CRADLE_CORE_VERSION", "").strip()
    if not version:
        version_file = root / CRADLE_CORE_VERSION_FILE
        if version_file.exists():
            version = version_file.read_text(encoding="utf-8").strip()
    if version:
        payload["cradle_core_version"] = version


def build_timeline_only_payload(root: Path) -> tuple[dict, list[str]] | None:
    """When there's no plan file to report, still try to sync just the
    ``AGENT.md`` §13/§14 timeline (Decision #108).

    The plan+tasks sync and the timeline sync are independent features —
    a project between phases, or one that hasn't started task-tracking yet,
    still has a Decisions log worth keeping in sync, and there is no reason
    the absence of ``DEVELOPMENT_PLAN.md`` should also block that.

    Returns ``None`` when there is genuinely nothing to report (no
    ``AGENT.md``, or its §13/§14 sections are both missing/malformed) — the
    caller then falls back to the original "no plan — nothing to report"
    message rather than sending an empty request.
    """
    payload: dict = {"contract_version": CONTRACT_VERSION, "client_version": CLIENT_VERSION}
    warnings = attach_timeline(root, payload)
    attach_cradle_core_version(root, payload)
    warnings.extend(attach_client_requests(root, payload))
    warnings.extend(attach_brd_snapshot(root, payload))
    # "Nothing to report" now means all the optional sections are absent —
    # a repo with no plan/AGENT.md but CRADLE_CORE_VERSION set still has
    # something worth syncing.
    if (
        "decisions" not in payload and "open_questions" not in payload
        and "cradle_core_version" not in payload and "client_requests" not in payload
        and "brd_snapshot" not in payload
    ):
        return None
    return payload, warnings


# ── BRD snapshot (B1, DT-CONTRACT.md §3.2) ───────────────────────────
#
# AGENT.md as structured data, so Luthen HQ can keep versions of the BRD and
# show a client what a change request changed. Generated at sync time from the
# file itself -- there is no second, hand-maintained copy to drift. One entry
# per top-level ``## `` section, hashed, tagged client-visible or internal.

_BRD_HEADING = re.compile(r"^##\s+(?:(\d+)\.\s+)?(.+?)\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
# Sections that carry no requirements and change for reasons that are not
# requirements changes: skipped entirely rather than stored as noise.
_BRD_SKIPPED_HEADINGS = frozenset({"status legend", "table of contents"})


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def parse_brd_sections(text: str) -> list[dict]:
    """Split AGENT.md into its top-level ``## `` sections.

    Each entry: ``key`` (the section number of ``## N. Title``, else a slug of
    the heading), ``heading`` (the full heading text), ``audience``
    (``client`` / ``internal``, from ``CLIENT_VISIBLE_SECTIONS``), ``sha256`` of
    the normalised section text, and ``body`` (markdown, heading line
    excluded). Fenced code blocks are not scanned for headings, so a ``## ``
    inside an example can't split a section. Front matter and the preamble
    before the first section are not part of any section.
    """
    sections: list[dict] = []
    current: dict | None = None
    body: list[str] = []
    in_fence = False

    def close() -> None:
        nonlocal current, body
        if current is None:
            return
        text_body = "\n".join(body).strip("\n")
        normalised = "\n".join(line.rstrip() for line in text_body.splitlines())
        current["body"] = normalised
        digest = hashlib.sha256(f"{current['heading']}\n{normalised}".encode()).hexdigest()
        current["sha256"] = digest
        sections.append(current)
        current, body = None, []

    for line in text.replace("\r\n", "\n").split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else _BRD_HEADING.match(line)
        if m:
            close()
            number, title = m.group(1), m.group(2).strip()
            if title.lower() in _BRD_SKIPPED_HEADINGS:
                continue
            key = number if number else _slug(title)
            current = {
                "key": key,
                "heading": f"{number}. {title}" if number else title,
                "level": 2,
                "audience": "client" if key in CLIENT_VISIBLE_SECTIONS else "internal",
            }
            body = []
        elif current is not None:
            body.append(line)
    close()
    return sections


def brd_source(root: Path) -> dict:
    """Where this snapshot comes from: branch, commit and commit time. Any git
    failure leaves that field ``None`` -- a sync never fails over provenance. HQ
    only versions the BRD from ``main``, so the branch is the field that
    matters."""
    branch = os.environ.get("BITBUCKET_BRANCH") or _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    sha = os.environ.get("BITBUCKET_COMMIT") or _git(root, "rev-parse", "HEAD")
    committed_at = _git(root, "show", "-s", "--format=%cI", sha) if sha else ""
    return {
        "branch": branch or None,
        "commit_sha": sha or None,
        "committed_at": committed_at or None,
    }


def attach_brd_snapshot(root: Path, payload: dict) -> list[str]:
    """Attach ``brd_snapshot`` to ``payload`` when AGENT.md has sections.
    Silent skip on no AGENT.md (same posture as ``attach_timeline``); an
    oversized snapshot is replaced by ``brd_snapshot: None`` plus
    ``brd_snapshot_error: "too_large"`` so HQ can tell "not sent" from "gone"."""
    warnings: list[str] = []
    agent_md = root / AGENT_MD_FILE
    if not agent_md.is_file():
        return warnings
    try:
        text = agent_md.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        warnings.append(f"could not read {AGENT_MD_FILE}: {exc}")
        return warnings
    sections = parse_brd_sections(text)
    if not sections:
        return warnings
    payload["brd_snapshot"] = {"doc": AGENT_MD_FILE, "source": brd_source(root), "sections": sections}
    # Measured on the whole payload, uncompressed, because that is what HQ caps.
    if len(json.dumps(payload).encode("utf-8")) > MAX_PAYLOAD_BYTES:
        drop_brd_snapshot(payload)
        warnings.append("BRD snapshot is too large to send; skipped")
    return warnings


def drop_brd_snapshot(payload: dict) -> None:
    """Mark the snapshot "not sent" rather than omitting it, so HQ can tell an
    oversized BRD from one that is gone."""
    payload["brd_snapshot"] = None
    payload["brd_snapshot_error"] = "too_large"


class PayloadTooLarge(RuntimeError):
    """HQ answered 413: the decompressed body is over its size cap."""


# ── Git attribution ─────────────────────────────────────────────────


def _git(root: Path, *args: str) -> str:
    """Run git and return stdout, or "" on any failure.

    ``encoding``/``errors`` are explicit and non-negotiable: ``text=True`` alone
    decodes with the *locale* encoding, which on a Windows console is cp1252.
    Git output here includes commit subjects and bodies, and any em-dash or emoji
    in one of those raises UnicodeDecodeError — silently breaking attribution on
    every repo whose commit messages aren't pure ASCII (i.e. most of them).
    """
    try:
        out = subprocess.run(
            ["git", *args], cwd=str(root), capture_output=True, timeout=15,
            encoding="utf-8", errors="replace",
        )
        return out.stdout.strip() if out.returncode == 0 and out.stdout else ""
    except Exception:
        return ""


def attribution_map(root: Path, plan_path: str) -> dict[str, str]:
    """Map major-task ref → the git author email that completed it.

    Three sources, most to least reliable:

    1. The commit whose message carries CLAUDE.md's mandated trailer,
       ``Major task N done per DEVELOPMENT_PLAN.md``. This is exact, and it is
       available *because* CLAUDE.md requires that line in every Cradle project.
    2. A pickaxe over the plan file for the task's title — catches projects that
       worded their commit differently.
    3. ``git config user.email`` — better than nothing when a repo has neither.

    Anything unresolved is simply omitted; Luthen HQ treats a missing reporter as
    normal, not as an error.
    """
    found: dict[str, str] = {}

    log = _git(root, "log", "--format=%ae%x1f%s%x1e", "-n", "500")
    for entry in log.split("\x1e"):
        if "\x1f" not in entry:
            continue
        email, _, subject = entry.strip().partition("\x1f")
        m = _TRAILER.search(subject)
        if m and m.group(1) not in found and email:
            found[m.group(1)] = email

    # The trailer usually lands in the body rather than the subject; search both.
    body_log = _git(root, "log", "--format=%ae%x1f%B%x1e", "-n", "500")
    for entry in body_log.split("\x1e"):
        if "\x1f" not in entry:
            continue
        email, _, message = entry.strip().partition("\x1f")
        m = _TRAILER.search(message)
        if m and m.group(1) not in found and email:
            found[m.group(1)] = email

    return found


def fallback_email(root: Path, plan_path: str, title: str) -> str | None:
    """Pickaxe the plan file for a task title, else the local git identity."""
    email = _git(root, "log", "-1", "--format=%ae", "-S", title, "--", plan_path)
    if email:
        return email
    return _git(root, "config", "user.email") or None


def apply_attribution(root: Path, payload: dict, plan_path: str) -> None:
    """Stamp ``reporter_email`` onto completed major tasks, in place.

    Only ``done`` majors are attributed. A task still in progress has no single
    person who finished it, and sub-tasks are too fine-grained to attribute
    honestly from git history.
    """
    by_ref = attribution_map(root, plan_path)
    for task in payload["tasks"]:
        ref = task["external_ref"]
        if "." in ref or task["status"] != "done":
            continue
        email = by_ref.get(ref) or fallback_email(root, plan_path, task["title"])
        if email:
            task["reporter_email"] = email


# ── Transport ───────────────────────────────────────────────────────


def post_snapshot(base_url: str, key: str, payload: dict) -> dict:
    """POST the snapshot, retrying transient failures. Raises on final failure.

    The body is gzip-compressed (stdlib `gzip`, no new dependency) — the
    §13/§14 timeline arrays are free-text and compress well, and this is
    the main lever on the wire-bytes side of the DT sync resource cost
    (Decision #115). Purely a transport change: the JSON shape and
    `contract_version` are untouched, so an un-updated Luthen HQ build that
    doesn't decompress `Content-Encoding: gzip` would fail — that is why
    this ships together with the server-side decoder, not ahead of it.
    """
    url = base_url.rstrip("/") + "/api/sync/delivery"
    body = gzip.compress(json.dumps(payload).encode("utf-8"))
    last: Exception | None = None

    for attempt in range(1, RETRIES + 1):
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={
                "Content-Type": "application/json",
                "Content-Encoding": "gzip",
                "Authorization": f"Bearer {key}",
                "User-Agent": f"hq_report/{CLIENT_VERSION}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            # 4xx means the payload or the key is wrong. Retrying cannot fix
            # that, and hammering a rejecting server just fills its sync log.
            if exc.code == 413:
                raise PayloadTooLarge(f"HQ rejected the sync (413): {detail}") from exc
            if 400 <= exc.code < 500:
                raise RuntimeError(f"HQ rejected the sync ({exc.code}): {detail}") from exc
            last = RuntimeError(f"HQ error {exc.code}: {detail}")
        except Exception as exc:
            last = exc
        if attempt < RETRIES:
            # Plain sleep with a fixed backoff — no jitter, because a handful of
            # repos syncing is never a thundering herd.
            import time
            time.sleep(2 ** (attempt - 1))

    raise RuntimeError(f"could not reach Luthen HQ after {RETRIES} attempts: {last}")


def poll_for_patch(base_url: str, key: str) -> dict | None:
    """GET the patch-flag/pending-CR poll endpoint (Phase 9a MT2, AGENT.md
    §19), right after a successful sync, same run.

    Returns ``None`` on any failure. This is purely informational — the
    sync's success/exit code is already decided by ``post_snapshot`` above,
    and a poll going down must never turn a good sync into a bad one.
    """
    url = base_url.rstrip("/") + "/api/sync/delivery/poll"
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {key}", "User-Agent": f"hq_report/{CLIENT_VERSION}"}
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def get_cr_file(base_url: str, key: str, cr_code: str) -> tuple[bytes, str, str]:
    """GET a forwarded CR's markdown file (CR-SYSTEM-ARCHITECTURE.md §5.4).
    Returns ``(bytes, X-CR-Revision, X-CR-SHA256)``. Raises on any failure —
    the caller (``pull_crs``) decides how to report it."""
    url = base_url.rstrip("/") + f"/api/sync/delivery/client-requests/{cr_code}"
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {key}", "User-Agent": f"hq_report/{CLIENT_VERSION}"}
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
        body = resp.read()
        revision = resp.headers.get("X-CR-Revision", "")
        sha256 = resp.headers.get("X-CR-SHA256", "")
    return body, revision, sha256


def ack_cr_file(base_url: str, key: str, cr_code: str, *, revision: int, sha256: str) -> None:
    """POST the ack (CR-SYSTEM-ARCHITECTURE.md §5.4). Raises on any failure."""
    url = base_url.rstrip("/") + f"/api/sync/delivery/client-requests/{cr_code}/ack"
    body = json.dumps({"revision": revision, "sha256": sha256}).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": f"hq_report/{CLIENT_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
        resp.read()


def pull_crs(root: Path, base_url: str, key: str, *, only_cr: str | None = None) -> int:
    """``--pull-crs`` (CR-SYSTEM-ARCHITECTURE.md §6.3). Never runs git, never
    executes file content, writes only under ``docs/client-requests/``."""

    poll = poll_for_patch(base_url, key)
    if poll is None:
        print("hq_report: could not reach Luthen HQ for the CR poll", file=sys.stderr)
        return 1

    pending = poll.get("pending_crs") or []
    if only_cr:
        pending = [p for p in pending if p.get("cr_code") == only_cr]
        if not pending:
            print(f"hq_report: {only_cr} is not pending for this project")
            return 0

    register_state = local_cr_register_state(root)
    target_dir = root / "docs" / "client-requests"
    exit_code = 0

    for entry in pending:
        cr_code = entry.get("cr_code")
        reason = entry.get("reason")

        if reason == "withdraw_requested":
            print(f'hq_report: {cr_code} withdrawal requested by client. Tell Claude Code: "{cr_code} withdrawn"')
            continue
        if reason == "rework_requested":
            # The client said a delivered CR is not right. Nothing to fetch: the CR
            # file is unchanged, so this only tells the developer, every poll, until
            # the register shows the CR delivered again.
            why = " ".join(str(entry.get("rework_reason") or "").split()) or "no reason given"
            print(
                f'hq_report: {cr_code} was sent back by the client for rework: "{why}". '
                f'Tell Claude Code: "{cr_code} needs rework"'
            )
            continue
        if reason not in ("new", "revision"):
            continue

        filename = entry.get("filename") or ""
        if not _CR_FILENAME_RE.match(filename):
            print(f"hq_report: refusing {cr_code} — unsafe filename {filename!r}", file=sys.stderr)
            exit_code = 1
            continue

        if reason == "revision":
            state = register_state.get(cr_code)
            if state is not None and state not in ("received", "clarifying"):
                print(f"hq_report: {cr_code} is past clarification; revision rejected locally, contact PM")
                continue

        try:
            body, revision_header, sha_header = get_cr_file(base_url, key, cr_code)
        except Exception as exc:
            print(f"hq_report: could not fetch {cr_code}: {exc}", file=sys.stderr)
            exit_code = 1
            continue

        actual_sha = hashlib.sha256(body).hexdigest()
        if actual_sha != sha_header or actual_sha != entry.get("sha256"):
            print(f"hq_report: {cr_code} sha256 mismatch on download, skipped", file=sys.stderr)
            exit_code = 1
            continue

        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / filename
        if reason == "new" and target_path.exists():
            if target_path.read_bytes() != body:
                print(f"hq_report: {filename} already exists with different content, skipped", file=sys.stderr)
                exit_code = 1
                continue
            # Identical content -- nothing to write, just ack below.
        else:
            target_path.write_bytes(body)  # exact bytes, no newline normalisation

        try:
            revision_num = int(revision_header) if revision_header else int(entry.get("revision") or 1)
            ack_cr_file(base_url, key, cr_code, revision=revision_num, sha256=actual_sha)
        except Exception as exc:
            print(f"hq_report: wrote {filename} but ack failed: {exc}", file=sys.stderr)
            exit_code = 1
            continue

        print(f'hq_report: pulled {cr_code} ({filename}). Tell Claude Code: "we have a new CR" ({cr_code})')

    return exit_code


def _normalise_newlines(text: str) -> str:
    return text.replace("\r\n", "\n")


def self_update(base_url: str, key: str, target: Path) -> str:
    """Fetch the canonical copy of this script from HQ and overwrite ``target``.

    This is what keeps the copied-script model (Decision #78 D3) maintainable:
    the copies can pull their own updates instead of needing N manual re-copies.

    Whether to update is decided by comparing the served source with the local
    file (line endings normalised), not by the version strings: a content fix
    that shipped without a version bump must still reach the copies. Any
    failure raises ``RuntimeError`` naming the HTTP status and URL — never the
    key — and leaves ``target`` untouched.
    """
    url = base_url.rstrip("/") + "/api/sync/client"
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {key}", "User-Agent": f"hq_report/{CLIENT_VERSION}"}
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} from {url}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"could not reach {url}: {exc.reason}") from None
    except (ValueError, OSError) as exc:
        raise RuntimeError(f"bad response from {url}: {exc}") from None

    source = payload.get("source") if isinstance(payload, dict) else None
    if not isinstance(source, str) or "CLIENT_VERSION" not in source:
        raise RuntimeError(f"refusing to install an implausible script body from {url}")
    version = payload.get("client_version") or "?"

    local_bytes = target.read_bytes()
    local_text = local_bytes.decode("utf-8", errors="replace")
    served = _normalise_newlines(source)
    if _normalise_newlines(local_text) == served:
        return f"already current ({CLIENT_VERSION})"

    # Keep the local file's line-ending style so a Windows checkout with
    # autocrlf does not turn every --update into a whole-file diff.
    new_bytes = (served.replace("\n", "\r\n") if b"\r\n" in local_bytes else served).encode("utf-8")
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=target.parent, delete=False, suffix=".tmp") as tmp:
            tmp_path = tmp.name
            tmp.write(new_bytes)
        shutil.copymode(target, tmp_path)
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    if version == CLIENT_VERSION:
        return f"updated (content changed, version still {version})"
    return f"updated {CLIENT_VERSION} → {version}"


# ── CLI ─────────────────────────────────────────────────────────────


def build_payload(
    root: Path, plan_file: Path, *, plan_path: str, attribute: bool = True
) -> tuple[dict, list[str]]:
    """Returns ``(payload, timeline_warnings)``.

    Timeline warnings are kept out of ``payload`` itself — that dict is the
    literal wire body (also what ``--dry-run`` prints), and a diagnostic list
    has no place riding inside it. ``main()`` prints these to stderr instead,
    the same channel HQ's own response warnings already use.

    A ``PlanError`` is caught here, not left to propagate (Decision #139):
    before this, a template mismatch raised straight out of this function,
    which meant the caller had to abort the whole payload build *before*
    ``attach_timeline()`` ever ran — silently losing the AGENT.md §13/§14
    timeline sync too, even though ``attach_timeline`` is independently safe
    and was already proven decoupled from a *missing* plan file (Decision
    #108). A *malformed-but-present* plan deserves the same treatment as a
    missing one: no `plan`/`tasks` on the payload, but everything else still
    goes out. The parse error itself rides along as `plan_error` (`None` on
    a clean parse, so a later successful sync explicitly clears a
    previously-reported error rather than merely omitting the field — see
    docs/DT-CONTRACT.md §3.2 on why an *omitted* field means "not reported
    this sync," not "clear it").
    """
    payload: dict = {"contract_version": CONTRACT_VERSION, "client_version": CLIENT_VERSION}
    try:
        parsed = parse_plan(plan_file.read_text(encoding="utf-8"), plan_path=plan_path)
    except PlanError as exc:
        payload["plan_error"] = str(exc)
    else:
        payload.update(parsed)
        payload["plan_error"] = None
        if attribute:
            apply_attribution(root, payload, plan_path)
    timeline_warnings = attach_timeline(root, payload)
    attach_cradle_core_version(root, payload)
    timeline_warnings.extend(attach_client_requests(root, payload))
    timeline_warnings.extend(attach_brd_snapshot(root, payload))
    return payload, timeline_warnings


def _make_output_utf8_safe() -> None:
    """Stop a Windows console from turning a helpful error into a crash.

    Parse errors quote the plan's status markers (🔴 🟡 🟢 ⚪), and every Cradle
    project here is developed on Windows, where the console defaults to cp1252 —
    printing those would raise UnicodeEncodeError and replace an actionable
    message with a traceback. Best-effort: on any stream that cannot be
    reconfigured, we simply carry on.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _make_output_utf8_safe()
    parser = argparse.ArgumentParser(description="Report plan status to Luthen HQ.")
    parser.add_argument("--plan", default=None, help=f"plan file (default: {DEFAULT_PLAN})")
    parser.add_argument("--strict", action="store_true", help="exit non-zero on failure (CI)")
    parser.add_argument("--dry-run", action="store_true", help="print the payload, send nothing")
    parser.add_argument("--update", action="store_true", help="self-update from Luthen HQ")
    parser.add_argument(
        "--pull-crs", action="store_true",
        help="pull pending Client Request files into docs/client-requests/",
    )
    parser.add_argument("--cr", default=None, help="with --pull-crs, pull only this CR-NNN")
    args = parser.parse_args(argv)

    root = repo_root()
    load_env(root)
    base_url = os.environ.get("LUTHEN_HQ_URL", "").strip() or DEFAULT_HQ_URL
    key = os.environ.get("LUTHEN_HQ_KEY", "").strip()

    def fail(message: str) -> int:
        print(f"hq_report: {message}", file=sys.stderr)
        return 1 if args.strict else 0

    if args.update:
        # An explicit request, so every failure exits 1 — with or without
        # --strict — instead of the usual warn-and-carry-on posture.
        if not key:
            print("hq_report: --update needs LUTHEN_HQ_KEY", file=sys.stderr)
            return 1
        try:
            print(f"hq_report: {self_update(base_url, key, Path(__file__).resolve())}")
            return 0
        except Exception as exc:
            print(f"hq_report: self-update failed: {exc}", file=sys.stderr)
            return 1

    if args.pull_crs:
        if not key:
            print("hq_report: --pull-crs needs LUTHEN_HQ_KEY", file=sys.stderr)
            return 1
        return pull_crs(root, base_url, key, only_cr=args.cr)

    plan_path = args.plan or DEFAULT_PLAN
    plan_file = root / plan_path
    timeline_only = False
    plan_error: str | None = None
    if not plan_file.is_file():
        # Genuinely no plan to report — not a failure (Decision #108). A
        # project between phases, or one that hasn't started task-tracking
        # yet, is a normal state, so this never trips --strict.
        timeline_result = build_timeline_only_payload(root)
        if timeline_result is None:
            return fail(f"no plan at {plan_file} — nothing to report")
        payload, timeline_warnings = timeline_result
        timeline_only = True
    else:
        payload, timeline_warnings = build_payload(root, plan_file, plan_path=plan_path)
        plan_error = payload.get("plan_error")
        timeline_only = plan_error is not None

    # A plan that exists but doesn't match the template IS a real defect
    # (Decision #139) — unlike the no-plan-file case above, this does trip
    # --strict, even though (unlike the old behavior) something still gets
    # sent. `plan_error_exit` is reused at every return point from here on,
    # so partial success never masks a broken plan from CI.
    if plan_error:
        print(
            f"hq_report: {plan_path} does not match the Cradle plan template — {plan_error}",
            file=sys.stderr,
        )
    # A malformed Client Requests register row is a hard failure under
    # --strict too (section 6.1's "same as plan_error" rule) — everything
    # else in `timeline_warnings` (decisions/open_questions/etc.) only ever
    # warns, matching the existing lenient-by-default posture.
    cr_row_error = any(w.startswith("client requests row error:") for w in timeline_warnings)
    plan_error_exit = 1 if ((plan_error or cr_row_error) and args.strict) else 0

    for warning in timeline_warnings:
        print(f"hq_report: warning — {warning}", file=sys.stderr)

    if args.dry_run:
        print(json.dumps(payload, indent=2))
        return plan_error_exit

    # An unregistered repo is a normal state, not a failure: the feature is
    # opt-in per project and this script ships in repos that never enable it.
    # A broken plan template is still worth catching under --strict even so —
    # that is a local defect, independent of whether HQ sync is configured.
    if not key:
        print("hq_report: LUTHEN_HQ_KEY not set — skipping sync")
        return plan_error_exit

    try:
        result = post_snapshot(base_url, key, payload)
    except PayloadTooLarge as exc:
        # An HQ with a smaller cap than MAX_PAYLOAD_BYTES (one not yet
        # redeployed) still gets the plan and timeline: the BRD snapshot is the
        # only bulky optional field, so shed it and try once more.
        if not payload.get("brd_snapshot"):
            return fail(str(exc))
        print(
            f"hq_report: warning — {exc}; re-sending without the BRD snapshot",
            file=sys.stderr,
        )
        drop_brd_snapshot(payload)
        try:
            result = post_snapshot(base_url, key, payload)
        except Exception as retry_exc:
            return fail(str(retry_exc))
    except Exception as exc:
        return fail(str(exc))

    if timeline_only:
        if plan_error:
            print(
                f"hq_report: {plan_path} is broken — synced the AGENT.md timeline only "
                f"({result.get('decisions_synced')} decisions, "
                f"{result.get('open_questions_synced')} open questions); "
                "fix the plan and re-sync"
            )
        else:
            print(
                f"hq_report: no {plan_path} — synced AGENT.md timeline only "
                f"({result.get('decisions_synced')} decisions, "
                f"{result.get('open_questions_synced')} open questions)"
            )
    else:
        counts = f"{result.get('inserted', 0)} new, {result.get('updated', 0)} updated"
        print(
            f"hq_report: synced phase {payload['plan'].get('number')} "
            f"({result.get('tasks_upserted', 0)} tasks — {counts})"
        )
    for warning in result.get("warnings") or []:
        print(f"hq_report: warning — {warning}", file=sys.stderr)

    poll = poll_for_patch(base_url, key)
    if poll and poll.get("patch_available"):
        print(
            f"hq_report: a newer Cradle Core version is available "
            f"({poll.get('latest_cradle_core_version')}) — see Luthen HQ"
        )
    for pending in (poll.get("pending_crs") if poll else None) or []:
        cr_code, reason = pending.get("cr_code"), pending.get("reason")
        if reason == "new":
            print(
                f'hq_report: {cr_code} "{pending.get("title")}" waiting '
                f'(new, rev {pending.get("revision")}). Run: make cr-pull'
            )
        elif reason == "revision":
            print(f"hq_report: {cr_code} revision {pending.get('revision')} available. Run: make cr-pull")
        elif reason == "withdraw_requested":
            print(f'hq_report: {cr_code} withdrawal requested by client. Tell Claude Code: "{cr_code} withdrawn"')
    return plan_error_exit


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
