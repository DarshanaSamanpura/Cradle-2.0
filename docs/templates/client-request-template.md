---
cr_format: 1
cr_id: CR-NNN
title: <short title, no pipe characters>
project: <project display name, informational only>
analyst_project_id: <analyst Project.id UUID, or empty>
analyst_cr_id: <analyst ChangeRequest.id UUID, or empty>
issued_by: <hq | cradle-interim>
revision: 1
raised_on: <YYYY-MM-DD>
requested_by_role: <admin | project_user>
baseline_brd_version: <analyst BrdVersion.version, or empty>
baseline_exported_at: <exported_at of the hand-off AGENT.md, ISO 8601 UTC, or empty>
sections: [<N>, <N>]
approval_state: <pending | customer_approved | approved>
customer_approved_on: <YYYY-MM-DD, or empty>
vendor_approved_on: <YYYY-MM-DD, or empty>
priority: <normal | urgent>
supersedes: []
relates_to: []
quote_status: <indicative | pending | binding | n/a>
cost_delta: <amount, or empty>
currency: <ISO 4217 code such as USD, or empty>
time_delta_days: <days, or empty>
---

# CR-NNN — <Title>

Client Request (change request to a locked BRD). Save unchanged as
`docs/client-requests/CR-NNN-<slug>.md` in the project repo.

_Authoring note (vendor-only; not part of what the client sees): Part A uses
the client's language only, with no internal tool, repo or implementation
names. It is frozen once accepted; a later change of ask is a new CR that
lists this one in `supersedes` or `relates_to`. Luthen HQ stamps the real
number over the ID placeholder when it forwards the file._

## Part A — Client request

_Written by Luthen Analyst._

### A1. Summary

<2–4 sentences: what the client wants changed, and for whom.>

### A2. Business reason

<Why the client wants it now: driver, deadline, regulation.>

### A3. Requested changes

_One item per change. Items are the unit for splitting, deferring and
descoping, so each must stand on its own._

#### R1 — <short name>

- **Section:** §<N> <analyst section label>
- **Change:** <add | modify | remove>
- **Currently:** <quote or restate the baseline text; "nothing" for an addition>
- **Requested:** <the new requirement, as the customer confirmed it; a whole item or a whole section>
- **Acceptance:** <"The user can …": how the client will judge it done>
- **Need:** <must-have | nice-to-have>

#### R2 — <short name>

<same six fields as R1>

### A4. Not changing

<Confirmed non-goals, or "None".>

### A5. Open questions

_Name a functional area, never a person._

| # | Question | Section | Functional area | Blocking? |
|---|----------|---------|-----------------|-----------|
| A5.1 | <question> | §<N> | <functional area> | <Yes / No> |

### A6. Commercial impact

<Quote status, cost delta and time delta in prose, or "None".>

### A7. Approvals

- **Client approval:** <role, e.g. organisation admin>, <YYYY-MM-DD>; organisation requires approval of changes: <yes / no>
- **Luthen approval:** <YYYY-MM-DD, or "not required" (open question A2)>

### A8. Revisions

_Append-only. Revisions are allowed only before the CR is accepted._

<"Rev 2, YYYY-MM-DD: …" lines, or "None".>

## Part B — Delivery (Cradle)

_Filled by Claude Code at intake and confirmed by the developer.
Vendor-internal. The analyst never edits this part; developers never edit Part A._

### B1. Impact

| Item | Local section | Passages touched | Overrides decision | Notes |
|------|---------------|------------------|--------------------|-------|
| R1 | §<N> | <first few words of each passage> | <Decision N, or —> | <conflicts, overlaps> |

- **Size tier:** <fast path | plan | next phase>
- **New §14 questions:** <Q-numbers, or "none">
- **Conflicts:** <§10 / §15 / platform locks / other in-flight CRs, or "none found">

### B2. Notes

_Append-only, dated. Only facts git and the register can't show. Placement is in
the register; history is `git log --grep='Client-Request: CR-NNN'`. Never a
commit hash._

- <YYYY-MM-DD> — <fact>, or "None"
