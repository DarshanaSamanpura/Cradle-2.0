> **This is a worked example, not a real request.** It shows what a fully filled,
> closed-out CR file looks like in `docs/client-requests/`, referenced from
> `docs/reference/CLIENT-REQUESTS.md`. "Sentry" is a fictional personal
> health-records agent used only to make the example concrete.

---

```markdown
---
cr_format: 1
cr_id: CR-002
title: Export health records as PDF
project: Sentry
analyst_project_id: 7f3c2a9e-1b4d-4e8a-9c61-2d5f0b8e4a17
analyst_cr_id: c41e9b72-5a0f-4d3e-8b16-9e2a7c5d1f08
issued_by: hq
revision: 2
raised_on: 2026-09-15
requested_by_role: admin
baseline_brd_version: 3
baseline_exported_at: 2026-08-28T09:12:40Z
sections: [5, 8, 10]
approval_state: approved
customer_approved_on: 2026-09-16
vendor_approved_on: 2026-09-17
priority: normal
supersedes: []
relates_to: []
quote_status: binding
cost_delta: 1800
currency: USD
time_delta_days: 3
---

# CR-002 — Export health records as PDF

Client Request (change request to a locked BRD). Save unchanged as
`docs/client-requests/CR-002-export-health-records-pdf.md` in the project repo.

_Authoring note (vendor-only; not part of what the client sees): Part A uses
the client's language only, with no internal tool, repo or implementation
names. It is frozen once accepted; a later change of ask is a new CR that
lists this one in `supersedes` or `relates_to`. Luthen HQ stamps the real
number over the ID placeholder when it forwards the file._

## Part A — Client request

_Written by Luthen Analyst._

### A1. Summary

Users want to download their own health records as a PDF for a date range they
choose, so they can take a copy to a doctor's appointment. Only the person who
owns the records can download them, and nothing is sent to anyone else.

### A2. Business reason

Pilot users are copying records out by hand before GP visits. The client wants
this in the September pilot, ahead of the October launch.

### A3. Requested changes

_One item per change. Items are the unit for splitting, deferring and
descoping, so each must stand on its own._

#### R1 — Build a PDF of my records

- **Section:** §5 Capabilities
- **Change:** add
- **Currently:** nothing; records can only be read in the chat.
- **Requested:** On request, the assistant builds a PDF of the user's own records for a date range they choose. Mental-health notes are left out unless the user asks to include them.
- **Acceptance:** The user can ask for "my records from June to August as a PDF" and receives a file with exactly those records; mental-health notes appear only when the user asked for them.
- **Need:** must-have

#### R2 — Export button

- **Section:** §8 Interfaces
- **Change:** add
- **Currently:** nothing.
- **Requested:** An "Export PDF" button at the top of the chat opens a date picker and downloads the file.
- **Acceptance:** The user can click "Export PDF", pick two dates and download the file without typing a message.
- **Need:** nice-to-have

#### R3 — Allow export to the record owner

- **Section:** §10 Compliance & safety
- **Change:** modify
- **Currently:** Personal details stay inside the app and are never exported.
- **Requested:** Personal details are never shared with anyone else. The only export is a PDF of the user's own records, downloaded by that user.
- **Acceptance:** A download link opened by any other signed-in user, or by someone signed out, shows "not found".
- **Need:** must-have

### A4. Not changing

Sharing records with other people (family, doctors) by email or link. Printing
from inside the app.

### A5. Open questions

_Name a functional area, never a person._

| # | Question | Section | Functional area | Blocking? |
|---|----------|---------|-----------------|-----------|

None at issue. The delivery team's question of 2026-09-18 was answered in revision 2.

### A6. Commercial impact

Binding quote: USD 1,800, about 3 days of work.

### A7. Approvals

- **Client approval:** organisation admin, 2026-09-16; organisation requires approval of changes: yes
- **Luthen approval:** 2026-09-17

### A8. Revisions

_Append-only. Revisions are allowed only before the CR is accepted._

Rev 2, 2026-09-19: R1 clarified: mental-health notes are left out unless the
user asks to include them. Answers the delivery team's question of 2026-09-18.
No change to cost or time, so the approvals stand.

## Part B — Delivery (Cradle)

_Filled by Claude Code at intake and confirmed by the developer.
Vendor-internal. The analyst never edits this part; developers never edit Part A._

### B1. Impact

| Item | Local section | Passages touched | Overrides decision | Notes |
|------|---------------|------------------|--------------------|-------|
| R1 | §5 | "No export: records stay inside the app"; tool table (new row) | Decision 4 | Mental-health handling per §10 gate 11; raised Q7 |
| R2 | §8 | Chat header bullets (new bullet) | — | Uses the existing design preset; no §8 → Frontend design change |
| R3 | §10 | "PII handling: user-provided PII lives only …" | Decision 4 | Deliberate limit change: relaxes "never exported" to owner-only export; privacy-boundary gate unchanged |

- **Size tier:** plan
- **New §14 questions:** Q7 (resolved 2026-09-19 → Decision 14)
- **Conflicts:** §10 PII bullet ("never exported"), relaxed on purpose by R3 and confirmed by name at GATE A; no §15 or platform-lock conflict; no other in-flight CR on these passages

### B2. Notes

_Append-only, dated. Only facts git and the register can't show. Placement is in
the register; history is `git log --grep='Client-Request: CR-002'`. Never a
commit hash._

- 2026-09-18 — Q7 (mental-health notes in the export?) sent to HQ.
- 2026-09-19 — revision 2 answered Q7; approvals stand (A8).
- 2026-09-21 — CR-003 accepted on a different §8 passage; §8 pending both.
- 2026-09-23 — acceptance lines R1–R3 read back and confirmed by the developer; close-out notice sent to HQ.
```
