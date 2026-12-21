# Client Requests — register grammar, tag rules, and worked example

This is the full grammar backing `docs/protocols/CLIENT-REQUEST-INTAKE.md`. That file
covers the *procedure* (steps 0–12, gates, commits); this file covers the
*syntax* every CR touches in `AGENT.md` — the register table's cell rules, the
inline `[CR-NNN]` tag rules, the "pending" Status-line convention, and struck
replaced text — plus one before/after worked example. `hq_report.py` parses
the register on every push, so these rules are frozen: drifting from them
silently breaks that sync, not just the visual formatting.

Source of truth for the wider system design: `CR-SYSTEM-ARCHITECTURE.md` and
the `client_requests_workflow.md` proposal it builds on (both maintained by
Luthen HQ). This file is the in-repo copy of the parts a developer or Claude
Code needs while actually intaking or closing a CR here, so this checkout
never depends on having those documents to hand.

---

## 1. The register: `## Client requests`

**Placement:** an **unnumbered** H2 titled exactly `## Client requests`,
placed as the **last H2** in `AGENT.md`, preceded by a `---` rule. A new
project gets an empty stub (see `docs/templates/agent-md-template.md`); an
existing project adds it the first time a CR arrives.

**Exact markdown shape:**

```markdown
---

## Client requests

**Status:** register, not a spec section. Format fixed by Cradle; rows kept by Claude Code. The only place a CR's state lives. Full CR documents are in `docs/client-requests/`.
Markers: 🔴 received / clarifying · 🟡 accepted / partial · 🟢 done · ⚪ deferred · ⚫ rejected / withdrawn / superseded / absorbed.

> **Claude Code:** one row per CR, ascending, never deleted. Exactly 6 cells; no `|`
> inside a cell; no commit hashes. Keep the blank line before the link definitions.
> Never put CR rows in §13 or §14.

| CR | Title | Received | State | Sections | Delivery |
|----|-------|----------|-------|----------|----------|
| [CR-001] | Weekly summary in chat | 2026-09-02 | 🟢 done 2026-09-12 | §5 🟢, §8 🟢 | Phase 2 / Major Task 3 · Decision 12 |
| [CR-002] | Export health records as PDF | 2026-09-18 | 🟢 done 2026-09-23 | §5 🟢, §8 🟢, §10 🟢 | Phase 2 / Major Task 5 · Decision 14 |
| [CR-003] | Larger text option | 2026-09-20 | 🟡 accepted | §8 🟡 | Phase 2 / Major Task 6 · Decision 15 |
| [CR-004] | Share records with family | 2026-09-21 | ⚪ deferred → Phase 3 | §6, §9 | §12 Phase 3 · Decision 16 |
| [CR-005] | Voice notes | 2026-09-10 | ⚫ withdrawn 2026-09-18 → Decision 13 | §5 | — |

[CR-001]: docs/client-requests/CR-001-weekly-summary-in-chat.md
[CR-002]: docs/client-requests/CR-002-export-health-records-pdf.md
[CR-003]: docs/client-requests/CR-003-larger-text-option.md
[CR-004]: docs/client-requests/CR-004-share-records-with-family.md
[CR-005]: docs/client-requests/CR-005-voice-notes.md
```

The link definitions make every `[CR-NNN]` a clickable link to its CR file,
written once when the row is created.

### Cell rules (frozen — `hq_report.py` parses these on every push)

- **CR:** `^\[CR-\d{3,}\]$` — always the bracketed tag form, never a bare
  `CR-002`.
- **State:** `<marker> <word>[ <date>][ → <ref>]`, where `<ref>` is one of
  `Q<n>`, `Phase N`, `R<n> Phase N`, `Decision N`, `[CR-NNN]`.
- **Sections:** local §N numbers, `, `-separated. Bare (`§6, §9`) before
  acceptance; from acceptance on, each carries 🔴/🟡/🟢/⚪ for *this CR's*
  work in that section — that per-section marker is the "done or not"
  signal, independent of the row's own State cell.
- **Delivery:** one or more placements, then `Decision N`, all separated by
  ` · `. Always plain text, never a link. `—` until there is one.
- A **blank line must separate the table from the link definitions**, or a
  naive parser (and some Markdown renderers) swallow the definitions as
  table rows.

---

## 2. The inline provenance tag: `[CR-NNN]`

**Syntax:** a bare, un-backticked, uppercase `[CR-NNN]`, at the **end** of
the smallest changed unit (a bullet, a cell, a sentence), after any trailing
parenthetical. Outside `AGENT.md` it's plain text by design — it only means
something as an in-repo provenance marker.

**Rules:**

1. **Several tags: comma-and-space, oldest first** — `[CR-002], [CR-009]`.
   Never space-separated (`[CR-001] [CR-002]`) — Bitbucket's Python-Markdown
   renderer merges that into one link labelled CR-001 pointing at CR-002's
   file. Never adjacent either.
2. **Never follow a tag directly with `(` or `[`**, and **never start a
   line with one** — a line-leading `[CR-NNN]:` becomes a link definition,
   not a tag.
3. **Never on a `## N. Title` heading** — it breaks the section-number
   match the tooling and HQ's parsers rely on. A `###` heading may end with
   a tag.
4. **Never in the `#` cell of the decisions table, or the ref cell of
   §14** — either drops that whole table from HQ's sync. Put the tag at the
   **start** of the text in that cell instead.
5. **In the plan:** the CR goes only in the heading's parenthetical,
   `## Major Task N (CR-NNN): Title` (merge with any batch label, e.g.
   `(A1, CR-003)` — never two separate parentheticals), and in sub-tasks
   *after* the status marker.
6. **Tags carry no status and are never edited**, removed only when the
   change they mark no longer applies (rolled back after
   withdrawal/rejection/deferral, or superseded). When a later CR changes
   part of a tagged line, append the new tag; when it replaces the whole
   line, the old tag goes with the old text (see struck text, below).
7. A tagged §12 roadmap line or §14 question row does **not** by itself
   flip that section's Status line — only an in-scope §N spec edit does.
8. **Code:** extend derivation comments, e.g.
   `# DERIVED FROM AGENT.md §5 [CR-002]`. Never copy tags into prompt
   strings or seed text — those are agent-facing, not developer-facing.
9. If tag-adjacency rules ever prove error-prone in practice, the fallback
   is a backticked `` `CR-002` `` code span — unambiguous, but not
   clickable.

---

## 3. "Pending" on the section Status line

While a CR's edits to a section are **accepted but not yet built**, that
section's Status line reads:

``**Status:** 🟡 `[WIP]` — pending [CR-002] (PDF export)``

- **Several pending CRs, oldest first:**
  `pending [CR-002], [CR-003] (PDF export; larger text)`.
- **The old text stays binding** for all work except the pending CR's own
  major task, until the code ships. This matters most for §10 hard limits —
  a relaxation proposed by a pending CR is not in effect until it ships.
- The Status line is restored (normally `` 🟢 `[LOCKED]` ``) in the commit
  that ships the **last** of that section's CR work.
- §8 Frontend design is the one exception — a pending design change is
  noted only, never written into the Status line at accept.

## 4. Replaced text

While in flight, text a CR replaces stays visible, struck through:

```markdown
~~old text~~ — **superseded by [CR-002]**
```

The `— superseded by` suffix is what matters semantically (Bitbucket
renders `~~` as literal tildes, not strikethrough). Never strike text that
is itself still pending under another CR — edit it in place instead. The
struck text is **deleted** in the commit that ships the replacement; the
pre-change text survives in git history and in the CR's own A3 "Currently"
line.

---

## 5. Worked example — before and after

**Before** (§5, CR-001 already delivered):

```markdown
## 5. Capabilities — tools

**Status:** 🟢 `[LOCKED]`

- **Weekly summary:** every Monday the agent sends a summary of what the user recorded (Decision 12) [CR-001]
- **No export:** records stay inside the app; nothing is exported or shared (Decision 4).
```

**After the accept commit** (doc-only; nothing built yet):

```markdown
## 5. Capabilities — tools

**Status:** 🟡 `[WIP]` — pending [CR-002] (PDF export)

- **Weekly summary:** every Monday the agent sends a summary of what the user recorded (Decision 12) [CR-001]
- ~~**No export:** records stay inside the app; nothing is exported or shared (Decision 4).~~ — **superseded by [CR-002]**
- **Export as PDF:** on request the agent builds a PDF of the user's own records for a date range; sharing with anyone else stays out of scope (Decision 14) [CR-002]
```

Until delivery, the struck "No export" bullet is still binding for
everything except the CR-002 major task. **After the delivery commit:** the
Status line returns to `` 🟢 `[LOCKED]` ``, the struck bullet is gone, and
the tag stays.

A fully worked end-to-end example — intake, clarify, accept, build,
close-out, across the register, `§14`, `docs/decisions/DECISIONS.md`, and
`DEVELOPMENT_PLAN.md` — is `docs/reference/examples/CR-002-export-health-records-pdf.md`
(fictional; walks the same CR-002 this section illustrates).

---

## 6. What the client sees, and how to keep it accurate

Luthen HQ shows the client a **requirements history** (each change to the
business sections of `AGENT.md`, compared with the version before) and, per CR,
which requirement text it changed and which plan tasks implement it. Both come
from what `make hq-sync` already sends; two habits keep them right:

1. **Tag the plan.** Every `DEVELOPMENT_PLAN.md` task that implements a CR
   carries its code — in the Major Task heading's parenthetical (rule 5 in §2)
   or as a bracketed `[CR-NNN]` on a sub-task. HQ counts "3 of 5 tasks done"
   from these tags; an untagged task is invisible to the client's view of that
   CR.
2. **Keep a CR's spec edits inside the sections on its register row.** HQ
   attributes a changed `AGENT.md` section to a CR through the row's `Sections`
   cell (`§5` owns section 5). An edit to §8 under a CR that lists only §5 shows
   up for the client as an unattributed update, not as that CR's change.

**Which sections the client can read** is fixed in `hq_report.py`
(`CLIENT_VISIBLE_SECTIONS`: §1-§5 and §8-§12). The memory model, architecture,
decisions log, open questions, anti-patterns and the register itself are sent to
HQ but never shown to the client, and an edit confined to them does not create a
new BRD version. HQ versions the BRD from `main` only, so the client sees merged
work, not every branch.
