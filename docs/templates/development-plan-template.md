# {{Agent Name}} Development Plan — Phase {{N}}

**Source:** AGENT.md, locked at commit `{{commit-hash}}` ({{date}}).
**Plan written:** {{date}}.
**Status legend:** 🔴 todo · 🟡 in progress · 🟢 done · ⚪ deferred

This is a working document. Claude Code keeps it in sync with reality: as
sub-tasks complete, status markers update; as a major task ships, it
flips to 🟢. If scope drifts, the plan is edited explicitly (not
silently bypassed) and the AGENT.md decision log gets a row.

**Commit hashes don't live in this file** — they live in `git log` and
the compact major-task-done status report Claude Code emits per commit
(see `docs/protocols/DEVELOPMENT-PLAN.md` → Status reporting). The plan
tracks *what's left*; the rendered status tracks *what happened*.
Different artifacts, different audiences.

---

## Overview

{{2–3 sentences naming the major tasks for this phase and the order they
unblock each other. Read AGENT.md §5 (Capabilities), §11 (Integrations),
and §12 (Phase roadmap) to write this.}}

---

## How a Phase 1 plan is built

The domain work — what AGENT.md §5 and §11 ask for — is the project's own and
goes in its own major tasks (Major Task 1 below is the shape). **A per-user
project's Phase 1 plan also contains the major tasks marked (mandatory)
below, in this order**, after the domain work they depend on:

1. Domain capabilities and data (§5, §11) — the project's own, one or more majors
2. (mandatory) Roles and groups (§10 → Roles and groups)
3. (mandatory) Organization and agents (§3 → Organization and agents, §10 → Change policy)
4. (mandatory) Agent runtime (§7 → Models)
5. (mandatory) Screens (§8)
6. (mandatory) Post-implementation hardening — always last

Copy the mandatory blocks as they are, renumber them after the domain majors, then fill the `{{…}}` from AGENT.md. A
mandatory task is dropped only when AGENT.md says it does not apply (a single-
fabric project has no groups, chart or agents; §3 → Organization and agents
saying "none" drops task 3), and the drop is recorded under "Out of scope". A
question AGENT.md leaves 🔴 is surfaced before the plan is written, not guessed.

---

## Major Task 1: {{Domain capability — short name}}

**Goal:** {{one sentence — what the user can do when this task is done}}
**AGENT.md sections affected:** §5, §{{N}}
**Status:** 🔴 todo
**Estimated commits:** 1

### Sub-tasks
- 1.1 🔴 {{Service functions in `agent/services/<domain>/`, each `@requires("<resource>:<action>", risk=...)` with the risk class chosen from what it does; `entity=` where it acts on one record; `ledger=` for every total a §3 limit or budget counts}}
- 1.2 🔴 {{Tools in `agent/toolkits/<domain>.py`, each backed by a capability, with descriptions in the words people use (discovery finds tools by them)}}
- 1.3 🔴 {{For each record an agent seat waits on: a `@pile`; for each row-filtered resource: a `@case_record`}}
- 1.4 🔴 `make register-functions`; commit `registry.json` with the code
- 1.5 🔴 {{Tests}}

### Done when
{{Acceptance criterion — specific enough that the dev knows exactly when to
mark it 🟢. Example: "uploading a real invoice PDF files it under the right
client and a read returns it; a person without invoice:file is refused."}}

---

## Major Task 2 (mandatory): Roles and groups

**Goal:** every kind of user in AGENT.md §10 → Roles and groups exists as a group granting exactly its capabilities.
**AGENT.md sections affected:** §10 → Roles and groups
**Status:** 🔴 todo
**Estimated commits:** 1

### Sub-tasks
- 2.1 🔴 Appoint the first administrator: register, then `make authz-grant EMAIL={{admin}} CAPABILITIES="{{domain}}:*"`.
- 2.2 🔴 `backend/scripts/groups.py` (idempotent, run as that administrator through the `/api/admin/*` capabilities): one group per row of the §10 table with its capabilities; hidden fields as column restrictions; visible records as row restrictions; one tenant per organisation whose data must never mix.
- 2.3 🔴 The §10 table matches what exists — group names are the ones the org template's positions name.
- 2.4 🔴 Tests: for each role, one call it may make and one it may not; each hidden field absent from what it reads.
- 2.5 🔴 Only if §10 says `**Tenancy:** multi`: each organisation's first administrator with `make authz-grant EMAIL=… TENANT="…"`; the project's email verification, installed with `tenancy.install_email_verifier` (`AUTHORIZATION.md` §3), and tested; `make audit` Task 11 passes.

### Done when
Running the groups script twice on a fresh database leaves one group per §10 row, and a test proves, for every role, one allowed call, one refused call and each hidden field withheld.

---

## Major Task 3 (mandatory): Organization and agents

**Goal:** the starting chart from AGENT.md §3 is in the database with its groups bound, and each agent seat does its job on its events within its limits.
**AGENT.md sections affected:** §3 → Organization and agents, §10 → Change policy
**Status:** 🔴 todo
**Estimated commits:** 2 (chart and import; agent seats)

### Sub-tasks
- 3.1 🔴 `backend/agent/org_templates/{{project}}.json` from the starting chart: one position per row (key, title, job description, reports to, responsibilities, the §10 group names it holds); agent seats with `seat_type: "agent"`, a work pattern, no groups. The test suite validates the file.
- 3.2 🔴 `make org-import EMAIL={{admin}} TEMPLATE={{project}}` on a fresh database — imports the chart once and binds each position to its groups; run again after creating any missing group. Never edit the chart by hand afterwards: the database is the live chart.
- 3.3 🔴 For each agent seat in §3: delegations, limits (each with the sentence a person approves), budget, inbox deadline, subscriptions to its business events (with a pile and `stuck_after_hours` where it waits on records), its starting schedules from §3's "On a schedule" column (`/api/org/agents/{seat}/schedules`; `EVENT-DRIVEN-WORK.md` §12) and any pre-authorization — set through the setup conversation or the seat endpoints, each confirmed by a person.
- 3.4 🔴 Change policy (§10): the positions allowed to change the chart and agents hold the `org_*` / `org_agent:*` / `org_schedule:*` capabilities through their groups; a ceiling the framework cannot express is a 🔴, not invented code.
- 3.5 🔴 Tests: for each agent seat, its event wakes it and it calls a delegated capability through the gate; one call beyond a limit becomes an item in its supervisor's inbox (`backend/tests/routes/test_reference_seat_handler.py` is the pattern).

### Done when
`make org-import` on a fresh database builds the starting chart with every suggested group bound, and a test shows each agent seat acting on its event and an over-limit call reaching its supervisor's inbox.

---

## Major Task 4 (mandatory): Agent runtime

**Goal:** the agents run on the models AGENT.md §7 → Models names.
**AGENT.md sections affected:** §7 → Models
**Status:** 🔴 todo
**Estimated commits:** 1

### Sub-tasks
- 4.1 🔴 `backend/.env`: the provider key, `MODEL` (and routing, if §7 says so), `SEAT_MODEL`, `SETUP_ASSISTANT_MODEL`, `APPROVAL_CLASSIFIER_MODEL`, and `EMBEDDING_MODEL` when seats know documents.
- 4.2 🔴 Keep Cradle's reference runtime (`docs/reference/AGENT-RUNTIME.md`) unless §7 records why not; a replacement keeps every guarantee in its "Replacing a piece" section.
- 4.3 🔴 `make audit` prints no agent-runtime notes, or only ones §7 explains.
- 4.4 🔴 Smoke with the real model: a person chats with an agent seat that calls one delegated capability; an agent seat finishes its job on a real event; an inbox item is approved by a message.

### Done when
With the real model, a person chats with an agent seat that calls one delegated capability, an agent seat completes its job on a real event, and an inbox item is approved by a message.

---

## Major Task 5 (mandatory): Screens

**Goal:** people administer access, change the chart, set up and talk to their agents, and decide inbox items in the app.
**AGENT.md sections affected:** §8 → Frontend design
**Status:** 🔴 todo
**Estimated commits:** 2–3 (one per workflow, plus the project's own screens)

### Sub-tasks
- 5.1 🔴 §8 → Frontend design is 🟢 before any component code.
- 5.2 🔴 Access administration, following `frontend/.claude/workflows/05-authz-admin.md`: groups, members, restrictions, "My access".
- 5.3 🔴 Virtual employees, following `frontend/.claude/workflows/06-virtual-employees.md`: seat switcher, inbox and item, **the org chart with its editor** (add, move, retire positions; appoint people) — changing the chart is required, not optional — my agents, **setting up an agent by conversation**, talking to an agent, the agent seat page; spend and process views as §12 says.
- 5.4 🔴 The project's own screens for §5.
- 5.5 🔴 `make audit` Task 10 passes; the PR carries the ticked checklist C1–C15 (`docs/guides/FRONTEND-CONFORMANCE.md`).

### Done when
In the running app a manager changes the chart, sets up an agent seat by conversation and approves an inbox item, and `make audit` Task 10 passes.

---

## Major Task 6 (mandatory): Post-implementation hardening

**Goal:** the first `make dev` works end to end, and every hardening mandate holds.
**AGENT.md sections affected:** none
**Status:** 🔴 todo
**Estimated commits:** 1

### Sub-tasks
- 6.1 🔴 `make audit` clean — Tasks 1–3 and 5–11, including 9 (authorization), 10 (frontend conformance) and 11 (verified invitations); read its agent-runtime notes.
- 6.2 🔴 Task 4 — the Docker dev reconciliation in `docs/protocols/HARDENING-TASKS.md`, by hand.
- 6.3 🔴 HippoDb logging: every `HippoClient` call site per `docs/protocols/LOGGING.md`.
- 6.4 🔴 Smoke test: `make dev`, a chat answers on the first attempt, navigating away mid-stream leaves the UI usable.

### Done when
The chat stream works on first `make dev`, all applicable hardening tasks in `docs/protocols/HARDENING-TASKS.md` are covered by tests, and every HippoDb call site has logging.

---

## Notes / risks

- {{Things you noticed mid-planning that don't fit any task but matter.
  Schema decisions, library choices, dependencies on external systems,
  open questions that need resolution before a specific task starts.}}

## Out of scope for this phase

- {{Explicitly deferred work. Each entry should reference the AGENT.md
  §14 Open Question it relates to, OR be a new entry there. A dropped
  mandatory task is listed here with the AGENT.md line that drops it.}}

---

## Worked example — a small accounting practice (delete when filling in)

AGENT.md §3 has four positions — Managing Partner, Client Manager, Bookkeeper,
and an agent seat "Document Intake" beneath the Client Manager. §10 has three
roles (partners, client managers, bookkeepers; bookkeepers do not see fees) and
keeps the audit record 7 years. §5 has documents and clients. The plan:

1. **Documents and clients** — `document:upload/read/file`, `client:read`;
   `@pile("document:unfiled")`; a ledger metric `documents_filed`. Done when an
   uploaded PDF is filed under its client and a bookkeeper cannot read fees.
2. **Roles and groups** (mandatory) — three groups, `fee` hidden from
   `bookkeepers`. Done when each role has one allowed and one refused call.
3. **Organization and agents** (mandatory) — `org_templates/practice.json`,
   `make org-import`; Document Intake subscribed to `document.upload.succeeded`
   with `document:read`, `document:file`, a limit of 200 documents a day and a
   budget. Done when an upload wakes Intake, it files the document, and the
   201st in a day lands in the Client Manager's inbox.
4. **Agent runtime** (mandatory) — `MODEL=anthropic/claude-opus-5-5`,
   `SEAT_MODEL=anthropic/claude-sonnet-5-5`. Done when the real-model smoke passes.
5. **Screens** (mandatory) — workflows 05 and 06, plus the documents screen.
6. **Post-implementation hardening** (mandatory).
