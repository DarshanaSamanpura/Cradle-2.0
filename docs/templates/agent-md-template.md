---
agent_name: TBD
agent_hostname: behaviol.TBD.TBD
fabric_strategy: TBD              # per-user (required for authorization and agents) | single
languages: [en]
phase: 1
brd_status: pristine              # pristine → drafted → locked. See CLAUDE.md.
cradle_version: v2.4.0            # Cradle template version this project started from. Set by Cradle maintainers on release; don't hand-edit.
last_updated: TBD
---

# AGENT.md — Business Requirements Document

> **This is the source of truth for what this agent IS.**
> Code, prompts, seeds, and tests must trace to a section here.
> If they diverge, this doc is right and the code needs updating.
> If you change behavior, update this doc in the **same commit**.
>
> See `CLAUDE.md` for the BRD workflow rules and the platform mental model.

## Status legend

🟢 `[LOCKED]` — Decided. Cite `§13` if changing.
🟡 `[WIP]`    — In progress. May change soon.
🔴 `[OPEN]`   — Unanswered. Claude Code must ask before building anything that depends on this.

## Table of contents

1. [Identity](#1-identity)
2. [Purpose](#2-purpose)
3. [User profile](#3-user-profile)
4. [Domain knowledge — seed](#4-domain-knowledge--seed)
5. [Capabilities — tools](#5-capabilities--tools)
6. [Memory model](#6-memory-model)
7. [Architecture](#7-architecture)
8. [Interfaces](#8-interfaces)
9. [Data ownership](#9-data-ownership)
10. [Compliance & safety](#10-compliance--safety)
11. [Integrations](#11-integrations)
12. [Roadmap](#12-roadmap)
13. [Decisions log](#13-decisions-log)
14. [Open questions](#14-open-questions)
15. [Anti-patterns specific to this agent](#15-anti-patterns-specific-to-this-agent)

---

## 1. Identity

**Status:** 🔴 `[OPEN]`

The **product's** identity: its name, and the voice its agents share. Each agent's
own identity is its seat — title and job — in §3 → Organization and agents.

- **Product name:** TBD (`AGENT_NAME`, filled by `make init` — shown to people, and
  the prefix of every fabric name, slugged)
- **Hostname:** `behaviol.<domain>.<name>` (filled by `make init`)
- **One-line:** "<Product> helps <who> do <what>." — TBD
- **Voice / tone:** TBD — shared by its agents unless a seat's job says otherwise
  (e.g., warm + competent / formal + precise / casual + playful)
- **Personality traits:** TBD (3–5 adjectives)
- **Languages:** `en` (matches user per-message; agent replies in user's language)

> **Claude Code:** When this section becomes 🟢, reflect it into `backend/agent/role.py` —
> the persona section of the system prompt should derive from the values here.

---

## 2. Purpose

**Status:** 🔴 `[OPEN]`

- **Problem this agent solves:** TBD — what pain does the user feel that this agent removes?
- **Primary user:** TBD — one persona, in one sentence
- **Success criteria:** TBD — how do we know this works? (qualitative AND quantitative)
- **Non-goals:** TBD — what this agent will explicitly NOT do (prevents scope creep)

---

## 3. User profile

**Status:** 🔴 `[OPEN]`

- **Who talks to it:** TBD
- **Technical level:** TBD (end-user / power-user / dev)
- **Frequency / cadence:** TBD (daily / weekly / on-demand)
- **Channel:** Web UI primary; agent is reachable via SSE-streamed chat
- **Context:** TBD (what's the user doing when they reach for this agent?)

### Organization and agents

**Status:** 🔴 `[OPEN]`

The organization this product serves, as a chart of positions, and the agents
that hold some of those positions as virtual employees
(`docs/reference/VIRTUAL-EMPLOYEES.md`). The interview **proposes** this from
§3, §5 and §10; the developer approves or changes it before the BRD locks.

This is the **starting** chart. The plan turns it into a project org template
(`backend/agent/org_templates/<project>.json`) imported once at first run; after
that the database is the live chart and people change it through the app, within
§10 → Change policy. Do not edit this section for each reorganisation — only when
the starting chart itself changes.

**Starting chart**

| Key | Title | Reports to | Seat | Groups (§10) | Responsibilities |
|---|---|---|---|---|---|
| _(e.g. `practice_manager`)_ | _(Practice Manager)_ | _(—)_ | _(person)_ | _(`managers`)_ | _(one line each)_ |

**Agent seats** (rows of the chart above whose Seat is `agent`)

| Seat key | Job, in one sentence | Layer | Wakes on (business events) | On a schedule | Delegated capabilities | Limits | Budget | Supervised by |
|---|---|---|---|---|---|---|---|---|
| _(e.g. `document_intake`)_ | | _(business \| system)_ | _(e.g. `document:uploaded`)_ | _(e.g. every Monday 08:00, Asia/Colombo: last week's summary)_ | _(`document:file`, …)_ | _(e.g. invoices up to 500 only)_ | _(e.g. 200 calls a day, warn at 80%)_ | _(`client_manager`)_ |

- **No chart?** A project with no organization to model writes "none" and why;
  every person then gets an implicit seat — and a buddy once an administrator
  switches buddies on for their group (`CRADLE-DECISIONS.md` #114).
- **Buddies** (`CRADLE-DECISIONS.md` #114). Every person on the chart has one, opened
  by Cradle: chat only, with the rights of the seat they act in when they ask. Say
  which groups hold `buddy:chat`, whether people off the chart get one (switched on
  for their group), and any calls-a-day figure other than 300 / 50. Scheduled or
  event-driven work is an agent seat in the table above, never a buddy.
- Agents never act alone on an `irreversible` or `external` capability: the call
  goes to the supervising seat's inbox for approval (`CRADLE-DECISIONS.md` #22). Record
  any pre-authorization here, per seat.
- Every agent can schedule its own work, and people can schedule the agents they
  manage (`CRADLE-DECISIONS.md` #55). List the schedules the product starts with; each
  runs with the seat's authority at the time, and anything external still asks.

---

## 4. Domain knowledge — seed

**Status:** 🔴 `[OPEN]`

The agent's brain is seeded with a concept space at first run. Lives in `backend/agent/seed/`.

- **High-level domain:** TBD
- **Concept categories:** TBD (e.g., for a finance agent: `ACCOUNT`, `TRANSACTION`, `BUDGET_CATEGORY`)
- **Source materials / authority:** TBD (e.g., "PCG French accounting plan", "BPHS", "company policy doc v3.2")
- **Exclusions:** TBD (what will NOT be in the seed and why)
- **Phase 1 seed size estimate:** TBD nodes
- **Pointer:** detailed concept definitions live in `agent/seed/concepts.py`

> **Claude Code:** Don't fabricate domain content. If this section is 🔴 and the dev
> asks for a feature that depends on domain knowledge, ask them about it first.

---

## 5. Capabilities — tools

**Status:** 🔴 `[OPEN]`

What the agent can DO. Each tool has a tier (see CLAUDE.md → Tool loading).

| Tool name | Purpose | Tier | Trigger | External dep |
|---|---|---|---|---|
| _(none yet — fill as tools are added)_ | | | | |

> **Claude Code:** When the dev asks for a new tool, add a row here FIRST. Then
> implement in `backend/agent/toolkits/<domain>.py`, registered via `backend/agent/tools.py`'s
> `register_tool` (see `backend/CLAUDE.md` → Tool decomposition), write tests, ship in one commit.

---

## 6. Memory model

**Status:** 🔴 `[OPEN]`

- **Fabric strategy:** TBD (per-user / single-shared) HippoDb fabric — see `§7 Architecture`
- **Retention:** TBD (hot for N days, archived after, etc.)
- **Conflict resolution stance:** TBD (auto-merge with override gates / always ask user / ...)
  - Cradle's default uses the SDK identity-check pipeline. `memory_list_conflicts` and
    `memory_resolve_conflict` tools are always-on; the user is asked when concepts disagree.
- **Dreaming:** TBD (Y/N + cadence). Most starter agents don't dream. Locked-no
  for stateless capability agents — there's no accumulated cross-session
  experience worth consolidating when the agent doesn't hold an ongoing
  relationship with the user.
- **Conversation log:** Always on. This is the real short-term mechanism — no
  separate ST layer.
- **Business data in memory:** TBD — the project's tables are the primary source
  of business records; an agent may also remember business data where it helps it.
  Per agent (or "none"): what it may keep, and who may talk to it — the
  authorization framework does not filter or revoke what an agent remembers
  (`AUTHORIZATION.md` §11).

---

## 7. Architecture

**Status:** 🟡 `[WIP]` — partially set by `make init`, refined later

- **Fabric strategy:** TBD (per-user | single) — set by wizard. **Per-user is
  required** for authorization, the org chart and agents; single-fabric suits only
  a single-user tool with none of them.
- **Auth model:** TBD
  - Single-fabric: typically no auth or shared-team auth
  - Per-user: PostgreSQL + JWT + bcrypt (Cradle default — see `§13` Decision)
- **Storage:**
  - HippoDb fabric per [single | user]
  - PostgreSQL for app metadata: users, sessions, conversation index —
    per-user variant only; single-fabric never opens a connection
- **Frontend:** Vite + React + TS + Tailwind + Zustand + TanStack Query
- **Multi-agent:** agents are virtual employees holding seats on the org chart
  (§3 → Organization and agents). They never call each other; work moves between
  seats through business events (`CRADLE-DECISIONS.md` #17, #24).
- **Background jobs:** TBD — which `MEMORY_JOBS__*` are enabled?

### Models

**Status:** 🔴 `[OPEN]`

The model behind each part of the agent runtime. An empty setting falls back to
`MODEL`. Cradle ships a reference for each part; replace one only for a reason
recorded here.

| Part | Setting | Model | Notes |
|---|---|---|---|
| Chat with a person | `MODEL` (or `LLM_ROUTING_MODELS` + `LLM_ROUTER_MODEL`) | TBD | |
| An agent seat doing its job (on an event or a schedule) | `SEAT_MODEL` | TBD | |
| Setting up an agent by conversation | `SETUP_ASSISTANT_MODEL` | TBD | |
| Reading an approval written as a message | `APPROVAL_CLASSIFIER_MODEL` | TBD | |
| Searching the documents a seat knows (embeddings; never falls back to `MODEL`) | `EMBEDDING_MODEL` | TBD — `openai/text-embedding-3-small` unless there is a reason | empty: contents only, no search by meaning |

- **Agents scheduling their own work in chat** (`AGENT_SCHEDULING`): on by default —
  say here if the product turns it off, and why.

---

## 8. Interfaces

**Status:** 🟡 `[WIP]`

- **Web UI:** Mandatory. Vite/React/Tailwind. See `frontend/`.
- **CLI:** `backend/agent/cli.py` — for intermediate testing only (not a shipping interface).
- **HTTP API:** `backend/agent/server.py` (FastAPI)
  - `POST /api/register` (per-user variant) — also seeds the new user's
    HippoDb fabric (`scripts/seed_load.run`) before returning a token; if
    seeding fails, the just-created user row is rolled back and a `503` is
    returned so the email stays free to retry.
  - `POST /api/login`    (per-user variant) — also re-ensures the
    returning user's HippoDb fabric exists (`scripts/seed_load.run`),
    recreating and reseeding it if it was deleted out-of-band. Unlike
    `/api/register`, a failure here is best-effort and logged only — it
    never blocks login or touches the user row.
  - `GET  /api/me`
  - `GET  /api/health`
  - (Add per-feature endpoints as `§5` grows)
- **Chat — AG-UI** (CRADLE-DECISIONS.md #112): each message is one AG-UI run — an
  AG-UI `RunAgentInput` posted to the endpoint of whom it is with, answered with
  AG-UI events as `text/event-stream`. Per-user mode carries the JWT as
  `Authorization: Bearer <jwt>`. The frontend uses `@ag-ui/client` through
  `frontend/src/lib/agui.ts`.
  - `POST /api/agui/buddy` — the person's own buddy (`buddy:chat`, #114); with the
    screen in `context` `cradle.screen` it may consult the Screen Assistant, whose
    events come tagged with a `subagentRunId` (#115)
  - `POST /api/agui/seat/{seat_id}` — one of the person's agent seats (`org_agent:chat`)
  - `POST /api/agui/screen` — the company's Screen Assistant, the screen in `context`
    `cradle.screen`
  - `POST /api/agui/agent` — the single-fabric starter's one agent
  - Only the person's new message is read; the server keeps the conversation.
  - Events: the reply as text messages; tools as tool calls by name only; a fill as a
    `fill_form` tool call; `RUN_FINISHED`, or `RUN_ERROR` with a code when the run
    cannot go on. A run that raised approvals or questions for the person ends with
    interrupts, answered in the next run's `resume` (#113).
  - Refused before the stream starts: 401 (token), 403, 404, 409, 413 / 422 (too
    large or malformed — `backend/agent/agui/limits.py`).

### Frontend design

**Status:** 🔴 `[OPEN]`

- **Design approach:** TBD — `preset` / `bring-your-own` / `custom-from-scratch`
- **Design preset:** TBD — open `docs/design-systems/preview.html` for visual options (`minimal` / `warm` / `bold` / `data-dense` / `glass` / `playful` / `cinematic` / `neon-brutalist` / `cult-indie` / `custom`)
- **Primary colour override:** TBD — leave blank if the preset default is correct
- **Animation preference:** TBD — `none` / `subtle` / `full` (defaults to preset setting)
- **Custom overrides:** TBD — any component-specific deviations from the preset (e.g. "rounder buttons", "darker background")
- **Energy level (1–5):** TBD — 1 = calm/meditative, 3 = professional/neutral, 5 = fast/high-energy
- **Prompt file:** TBD — will be `docs/prompts/design-systems/<preset>.md`, loaded alongside `_base.md` on all FE coding sessions

> **Claude Code — on every FE task:**
>
> 1. **If this section is 🔴:** stop. Run the frontend design interview (`docs/protocols/BRD-INTERVIEW.md` →
>    "Frontend design — the visual interview") before writing a single line of component code.
>
> 2. **If this section is 🟢, approach = `preset`:** read the `Prompt file` path above. Load
>    `docs/prompts/design-systems/_base.md` + that file silently. Declare all `--ds-*`
>    CSS variables before any component code.
>
> 3. **If this section is 🟢, approach = `bring-your-own`:** the developer supplied an
>    external design system. Load the BYO prompt file saved at `Prompt file`. It may
>    supplement or replace parts of `_base.md`; follow the instructions inside it.
>
> 4. **If this section is 🟢, approach = `custom-from-scratch`:** the prompt file is the
>    saved agent-specific preset at `docs/prompts/design-systems/<agent-name>.md`.
>    It is a first-class preset identical to the 9 built-ins.
>
> 5. **In all 🟢 cases:** do **not** ask the developer what design system to use —
>    it is already decided and recorded here.
>
> 6. **To change the design:** propose an AGENT.md diff to this section first. Get
>    confirmation. Update the prompt file and code in the same commit.
>
> The `.claude/skills/frontend-design/SKILL.md` is always active and governs aesthetic
> quality. The prompt file resolves the specific tokens within that frame.

---

## 9. Data ownership

**Status:** 🔴 `[OPEN]`

What does this agent OWN (writes are authoritative) vs READ (source-of-record elsewhere)?

| Domain | Owned? | Source of record | Notes |
|---|---|---|---|
| _(fill per integration / data category)_ | | | |

> **Why this matters:** It tells future contributors which writes are safe and
> which require external authorization. Critical for compliance/audit trails.

---

## 10. Compliance & safety

**Status:** 🔴 `[OPEN]`

- **PII handling:** TBD
- **Access & visibility:** TBD — which kinds of user are there, and what may
  each see and change? Are some fields hidden from some users (salaries,
  personal details), or some records (only their own region, team, or
  customers)? Does the product serve several organisations whose data must
  never mix?
- **Audit logging:** TBD — whose actions must be traceable, and for how long
  must that record be kept? Are there records where even *viewing* them must
  be recorded?
- **Audit retention:** TBD days — becomes `AUDIT_RETENTION_DAYS`; `0` keeps
  every record forever. A client decision, never a default.
- **Pseudonymization rules:** TBD (catalog-driven recommended over regex — a
  fixed lookup table of known-sensitive terms is more auditable and easier
  to extend than a pile of regexes)
- **Hard gates** (things the agent MUST NEVER do, regardless of user request):
  TBD — for example moving money, contacting people outside the organisation,
  or deleting records. Which actions must always stay with a human? An action
  that only needs a person's approval is not a hard gate: declare it
  `irreversible` or `external` and the agent asks first.
- **Failure modes:** TBD (what happens when the agent's certainty is low?)

### Roles and groups

**Status:** 🔴 `[OPEN]`

Each kind of user from §3 and "Access & visibility" above, as a group of
capabilities (`docs/reference/AUTHORIZATION.md`). Groups are data: the plan creates
them once, after `make authz-grant` appoints the first administrator, and this
table stays the reviewable record of what each role may do. Positions on the chart
are granted groups, not people.

| Role (BRD term) | Group | Capabilities | Hidden fields | Visible records | Positions holding it |
|---|---|---|---|---|---|
| _(e.g. Bookkeeper)_ | _(`bookkeepers`)_ | _(`ledger:read`, `ledger:post`)_ | _(`employee.salary`)_ | _(own clients only)_ | _(`bookkeeper`)_ |

- **Tenancy:** TBD — `single` (one organisation) or `multi` (several whose data
  must never mix). For `multi`: name each organisation's first administrator, and
  how the application will verify a person's email before they join the tenant
  that invited them (an emailed link, a code, single sign-on). `make audit`
  Task 11 fails a `multi` project with no email verifier installed.

### Change policy

**Status:** 🔴 `[OPEN]`

Who may change the organization and its agents once the product is live. The app
enforces this; AGENT.md records it so it is reviewed with the BRD.

- **Changing the chart** (add, move, retire positions; appoint people): TBD
- **Creating and editing agent seats** (job, delegations, triggers): TBD — only
  people create seats, and never beyond their own authority
- **Schedules:** TBD — which positions may schedule work for the agents they
  manage (agents always manage their own); the shortest recurrence and the most
  schedules per agent if not the defaults (15 minutes, 25)
- **Ceilings** on the agent limits and budgets a manager may set: TBD
- **Always ask a person**, whatever the limits say: TBD
- **Undecided approvals:** TBD — how long before an inbox item moves up the chart

---

## 11. Integrations

**Status:** 🔴 `[OPEN]`

External systems the agent connects to.

| System | Direction | Auth method | Owner | Status |
|---|---|---|---|---|
| _(none yet)_ | | | | |

---

## 12. Roadmap

**Status:** 🟡 `[WIP]`

### Phase 1 (now) — foundational

- [ ] Identity locked (`§1` 🟢)
- [ ] Purpose locked (`§2` 🟢)
- [ ] Seed designed and loaded (`§4` 🟢, `backend/agent/seed/` populated)
- [ ] Core tools implemented (`§5` rows added, tools tested)
- [ ] Roles and groups created (`§10 → Roles and groups`), first administrator appointed
- [ ] Starting chart imported and agent seats set up (`§3 → Organization and agents`)
- [ ] Agent runtime wired to the chosen models (`§7 → Models`)
- [ ] Frontend design preset chosen and applied (`§8 → Frontend design` 🟢, CSS variables declared, preset prompt loaded)
- [ ] Frontend chat working end-to-end
- [ ] 80% coverage achieved on `agent/`

### Phase 2 — TBD

### Phase 3+ — TBD

---

## 13. Decisions log

**Status:** append-only — never delete, never edit (supersede with a new entry that links back)

The full log lives in `docs/decisions/DECISIONS.md` — append there, not
here, so this section never grows unbounded inside the BRD. Cradle's own
decisions are in `docs/decisions/CRADLE-DECISIONS.md` (Cradle's file, replaced
on upgrade — never append to it).

---

## 14. Open questions

**Status:** 🔴 = blocking. Resolved questions migrate to `docs/decisions/DECISIONS.md` (§13) with a `→ resolved` cross-ref left in place.

| # | Question | Status | Blocking? |
|---|----------|--------|-----------|
| Q1 | Which fabric strategy: per-user or single? | 🔴 | Yes (set by `make init`) |
| Q2 | What is the agent's primary user persona? (`§3`) | 🔴 | Yes |
| Q3 | What is the seed domain knowledge? (`§4`) | 🔴 | Yes |
| Q4 | What are the Phase 1 tools? (`§5`) | 🔴 | Yes |
| Q5 | What are the hard safety gates? (`§10`) | 🔴 | Yes |
| Q6 | Which frontend design preset? (`§8 → Frontend design`) | 🔴 | No — but must be answered before any FE work begins |
| Q7 | What is the starting org chart, and which seats are agents? (`§3 → Organization and agents`) | 🔴 | Yes |
| Q8 | Which roles become which groups? (`§10 → Roles and groups`) | 🔴 | Yes |
| Q9 | Who may change the chart and agents, within what ceilings? (`§10 → Change policy`) | 🔴 | Yes |
| Q10 | How long is the audit record kept? (`§10`) | 🔴 | Yes |

> **Claude Code:** Walk these in order with the dev when starting a session.

---

## 15. Anti-patterns specific to this agent

**Status:** grows over time. Add an entry whenever a contributor learns "don't do X" the hard way.

- _(none yet)_

> **Claude Code:** When you discover something a future contributor must not do
> (e.g., "don't reuse the conversation_id across sessions because Y"), record it here.

---

## Client requests

**Status:** register, not a spec section. Format fixed by Cradle; rows kept by Claude Code. The only place a CR's state lives. Full CR documents are in `docs/client-requests/`.
Markers: 🔴 received / clarifying · 🟡 accepted / partial · 🟢 done · ⚪ deferred · ⚫ rejected / withdrawn / superseded / absorbed.

> **Claude Code:** one row per CR, ascending, never deleted. Exactly 6 cells; no `|`
> inside a cell; no commit hashes. Keep the blank line before the link definitions.
> Never put CR rows in §13 or §14. See `docs/protocols/CLIENT-REQUEST-INTAKE.md` for the full procedure.

| CR | Title | Received | State | Sections | Delivery |
|----|-------|----------|-------|----------|----------|
