# REPORTING.md — Progress reporting format for development plans

Read this file at the start of every development plan (Step 1 of the
development phase). The formats here are mandatory during implementation —
use them at milestone moments, not continuously.

---

## Three formats, three contexts

**(a) Compact major-task-done report** — emit *every time* a major task
flips to 🟢, right before/after the commit:

```
═══ Major Task 2 done — SQLite Schema + Migration ═══

[████████░░░░░░░░░░░░] 40% (2/5 major tasks)
Tests:  174 passed at 100% coverage
Commit: 4b9d1f7 — schema: BLITZ services + per-row ingest

Next:   🟡 Major Task 3 — Analytical Tools (NL → SQL)
```

The progress bar uses `█` (filled) and `░` (empty) at width 20 so it
fits any terminal. Percentage matches blocks (one block ≈ 5%). Always
name the next major task so the dev knows what's coming.

**(b) Full status update** — emit when the dev asks *"where are we?"*
*"status?"* *"show progress"*, or any explicit progress request:

```
═══════════════════════════════════════════════════════════════
  Development Status — Phase 1
═══════════════════════════════════════════════════════════════

Progress:  [████████░░░░░░░░░░░░] 40% (2/5 major tasks)

  🟢 1. BLITZ Ingest Pipeline           commit a8f3c21
  🟢 2. SQLite Schema + Migration       commit 4b9d1f7
  🟡 3. Analytical Tools (NL → SQL)     sub-tasks 2/4
     ├─ 🟢 3.1 Query builder primitive
     ├─ 🟢 3.2 SQL injection guard
     ├─ 🟡 3.3 Tool registration         ← in progress
     └─ 🔴 3.4 Tests
  🔴 4. Dashboards (frontend)
  🔴 5. Auth + Upload UI

Tests:   174 passed / 0 failed / 100% coverage on backend/agent/
Branch:  main @ 4b9d1f7
═══════════════════════════════════════════════════════════════
```

Use `├─` `└─` for sub-task trees. The trailing `← in progress` marker
on the active sub-task makes the focus point obvious. Keep the box
≤ 65 chars wide so it doesn't wrap in narrow terminals.

**(c) In-progress sub-task view** — emit when a single major task spans
multiple sub-task completions and you want to keep the dev oriented
without dumping the full status:

```
Working on Major Task 3 — Analytical Tools

  3.1 🟢 Query builder primitive
  3.2 🟢 SQL injection guard
  3.3 🟡 Tool registration         ← in progress
  3.4 🔴 Tests
```

No box, no progress bar — this is a context refresher, not a milestone.

---

## Rendering rules

- **Always use `🔴 🟡 🟢 ⚪`** for status markers — matches the plan
  template and DEVELOPMENT_PLAN.md. Don't substitute other symbols
  (✓, ✗, [x]) — they break grep and the visual scan rhythm.
- **Progress bar:** 20 chars wide. Use `█` (FULL BLOCK) for filled,
  `░` (LIGHT SHADE) for empty. Not `=` and `-` — Unicode blocks read
  as a graphic; ASCII reads as text.
- **Box drawing:** use `═` (double horizontal) for top/bottom rules,
  `─` (single) for in-table separators if any. Don't mix `=` and `═`
  in the same block — it looks broken.
- **Tree markers:** `├─` for middle children, `└─` for the last. The
  trailing space and em-dash are not optional.
- **Always include the test summary line** in (a) and (b) — pass count,
  fail count, coverage. The status report is also a health check; a
  green progress bar with red tests is the bug pattern you want loud.
- **Always show the commit hash** when reporting a 🟢 major task — the
  dev needs that for any rollback / cherry-pick.

---

## When NOT to render

- Inside a code change tool result (Edit/Write/etc.) — just confirm in
  plain text.
- For one-line acknowledgments ("done", "renamed", "tests still pass").
- For internal-only status mid-tool-call sequences where the dev
  hasn't asked. Save the graphics for milestone moments and explicit
  requests; over-rendering trivializes them.
