# VIRTUAL-EMPLOYEES.md — agents as seats on the organization chart

> **Reading this file.** It is long (~90 KB): read the section you need, found by its
> heading (`## 4.`), not the whole file.
>
> | To work on | Read |
> |---|---|
> | The model in short | "The model, in one paragraph", below |
> | Organization chart templates | §1 → "As built — organization chart templates" |
> | Positions, holders, acting in one seat, seats as principals | §2 |
> | Creating, reassigning, retiring or stopping a seat; what a seat remembers | §3 |
> | The Screen Assistant · buddies | §3 → "The Screen Assistant" · "Buddies" |
> | Delegation, limits and the ledger, risk classes, budgets | §4 |
> | How work moves between seats today — events, case journal, subscriptions | §5a, then `EVENT-DRIVEN-WORK.md` |
> | Collaboration by work items and declared routes (not built) | §5 |
> | The inbox | §6, then `INBOX.md` |
> | Scoring and rewards (not built) | §7 |
> | One case end to end · what is still open | §8 · §10 |

> **Status: designed, and being built in phases.** Captured from the
> 2026-10-01/02 design sessions and recorded as `CRADLE-DECISIONS.md` #17–#25. It builds
> on the authorization framework (`AUTHORIZATION.md`), which *is* built for human
> principals, and on `CRADLE-DECISIONS.md` #12–#15. Sections are marked
> 🟢 decided by the developer · 🟡 proposed, not yet agreed · 🔴 open.
> "Decided" means agreed, not implemented: **what is built is said explicitly**,
> in an "As built" note where it lands. **The first phase is built**
> (2026-10-05): the
> organization chart — positions, holders and acting in one seat (§2) — and its
> templates (§1); agent seats with live delegation and the tool adapter (§4);
> limits with the seat ledger (§4); the inbox with the risk gate, deadlines,
> vacancies and budgets (§4, §6 — `INBOX.md`); event-driven work between seats,
> and the process map, case view and bottleneck view as data (§5a —
> `EVENT-DRIVEN-WORK.md`). Agents run on Cradle's reference runtime — chat with
> an agent seat, a seat working on events, the setup assistant and the approval
> classifier — or on the project's own (`AGENT-RUNTIME.md`, `CRADLE-DECISIONS.md` #45,
> #46). Screens are built per project from `docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md`;
> the template ships building blocks, not screens. **Not built:** collaboration
> between seats by work items and declared routes (§5); the judgment layer (§4);
> scorecards and rewards (§7).
>
> The leaders' version of the same ideas, without the mechanics, is the PDF
> *The Virtual Employee Organization* (kept outside the repo). This is the
> engineering version: what the model is, what it adds to the framework, and
> where it is still undecided.

**The model, in one paragraph.** Every agent is a Buddy, and every Buddy holds a
**seat** on the organization's real chart (§2). Seats are **positions** —
"Accounts Payable Accountant", "Order Desk, Colombo" — held by a human or an
agent; authority belongs to the position, not to whoever holds it (§2). A manager
creates an agent the way they open a vacancy: as a seat under their own, given
capabilities from their own authority, which only ever shrinks on the way down
(§3, §4). Seats ask each other for help through structured **work items** routed
to a seat by capability along **declared routes**, and a request never carries
the asker's authority (§5). People supervise through an **inbox** of what the
agents could not settle (§6). Each seat's results are scored against ground
truth, and its authority follows its record (§7). The enforcement underneath is
the existing framework, unchanged in kind: one gate, groups as the only grant
path, events checked at delivery, a complete audit trail.

## Scope

**In scope:** what an agent *is* in the multi-agent architecture — the question
`AUTHORIZATION.md` §11 deferred to "elsewhere". Positions, seats, delegation,
collaboration, supervision and performance, and what each needs from the
framework.

**Not in scope:**

- **The authorization framework itself.** This document extends it; where it
  needs a change, it says so and the change is made in `AUTHORIZATION.md`.
- **Project policy** — which positions exist, what an AP clerk may approve, the
  tolerance on an invoice match. That is each project's BRD, configured on top of
  the model (`CRADLE-DECISIONS.md` #15).
- **Special agents** (data science, reconciliation with direct database access),
  which stay outside the framework as `AUTHORIZATION.md` §2 describes.
- **Outbound contact law** — disclosure that a caller is an AI, consent, opt-out —
  is each project's to handle; Cradle provides no default (decided 2026-10-02).
- **How an agent thinks.** The model, its prompt, its HippoDb fabric and its tools
  are unchanged by any of this, apart from *which* tools it receives (§4).

**This overturned two stack-wide locks** (`CRADLE-DECISIONS.md` #17): `CLAUDE.md`'s "No
agent-network module in Cradle" and `AGENT.md`'s `networked: false`. Their text
changed on 2026-10-03, in the commit that built the organization chart; the
`networked` key was retired on 2026-10-06 (`CRADLE-DECISIONS.md` #42), when AGENT.md
gained `§3 → Organization and agents`.

---

## 1. Why seats, not chat windows 🟢

The agents most products ship are a conversation with a model and some actions
attached. They fail in operations for four reasons that no better model fixes:
per-step accuracy compounds across a process; the agent has no standing, so it is
given either useless or dangerous access; it forgets how the work is done; and
nobody answers for what it did.

Organizations already have a structure that makes a new employee trustworthy on
their first day — a role, a manager, limits on authority, a record, and a way to
earn more. The design puts agents inside that structure rather than building a
parallel one, so the organization's existing ways of running itself carry over
unchanged. The value is measured as work closed end to end and the time it takes
a person to decide an exception, not as conversations held.

Five kinds of work recur across every domain the developer has in hand (catering,
adult care, accounting) and the ones in view (hospitals, airports, warehouses):
**intake and triage, match and reconcile, chase and coordinate, watch and alert,
and answering and acting hands-free.** They are the building blocks a project
configures, not a product per domain. This document is about the organizational
model those patterns run inside; the patterns themselves are a later document.

### The enterprise this points to 🟢

*The developer's framing, 2026-10-03.* An organization chart is the structure of
a business, and its business functions run inside that structure. ERPs already
work this way: the organization structure — company codes, plants, cost centres,
roles — decides who may post, approve and see what, and industry templates exist
because a hospital and a warehouse differ in configuration, not in kind. Two
things change when the system is agentic. Any box on the chart can be held by a
person or an agent; and the system is customized by talking to it, with
functions run automatically by agents or by hand through a person's assistant.
That is not AI added to an ERP. It puts agents in the workforce, held to the
structure people already trust — a working model of AI and people working
together safely.

**What makes it safe is not the agents.** It is three rules the design keeps:
authority belongs to the position and only shrinks on the way down (§3); every
agent seat traces up to a person who answers for it (§2); and whatever a model
produces is a proposal until a person approves it (§4, `CRADLE-DECISIONS.md` #21).
The last rule is what makes "customize it in natural language" safe. It never
means the system rewrites itself on request: a person states what they want, a
model drafts a declared, reviewable change — a condition, a delegation, a seat,
a subscription — the person approves it, and it is recorded. **Natural language
is the interface; declared configuration is the product.** If that line blurs,
the safety goes with it. It is the same line Cradle draws for its own code,
where the BRD changes first and the code follows.

**Four layers, not one.** The chart says who answers for what, not how work
flows: order-to-cash crosses sales, warehouse and finance. An agentic enterprise
is therefore four layers, each declared and each governed:

| Layer | Says | Here |
|---|---|---|
| Structure | Who answers for what | Positions and holders (§2–§3) |
| Capabilities | What can be done, and by whom | The registry, groups and delegation (§4, `AUTHORIZATION.md`) |
| Process | How work moves between seats | Declared subscriptions and the generated process map (§5a) |
| Records | What is true | The business data, read through the gate; the case journal (§5a) |

Industry templates start with the structure (organization chart templates for
ten domains) and should in time carry typical processes as well.

### As built — organization chart templates (2026-10-03) 🟢

`CRADLE-DECISIONS.md` #29. One JSON file per business domain in
`backend/agent/org_templates/`, validated when loaded. A template position has a
key, title, job description, reporting line, `seat_type`, plain-language
responsibilities and — for a human seat — suggested group names, or — for an
agent seat — its work pattern (the five above). **No capability keys:** what
`ap_staff` may do is each project's to map to its own capabilities.

**Importing copies.** `POST /api/org/templates/{key}/import` creates every
position — or one `branch` of the template — as ordinary rows, beneath a human
seat the caller manages, or as the chart's root for a caller outside the chart.
All or nothing. Human seats arrive vacant and agent seats with nothing
delegated. Each position keeps its job description (`positions.description`) and
`template_ref` (`adult_care@2:ap_matching`) as provenance only: nothing links
back, so improving a template never restructures a running organization.
Suggested groups come back in the result rather than being created empty.
Templates that open agent seats need `org_agent:create` as well.

**Every chart has a System Administrator** (`CRADLE-DECISIONS.md` #98). A template
marks exactly one human position `"system_administrator": true` — the one who runs
the system: who may sign in, the groups, the chart and its agents, and the system
agents beneath it. It may be a position of its own or one that also does other
work (an owner who is the administrator too). A template marking none, or two, is
refused when loaded. Importing marks it on the chart (`positions.system_administrator`,
one per company) unless the company has one already; the result's
`system_administrator` names the key it marked, or is null. The ten built-in
templates (version 2) each have a *System Administrator* under their root. The mark
moves with `PUT /api/org/positions/{id}/system-administrator`
(`org_position:mark_system_administrator`, within your part of the chart, from a
position also within it) and is never lost: the marked position is not retired until
the mark has moved. The chart shows it as `system_administrator` on each position.

| Endpoint | Capability |
|---|---|
| `GET /api/org/templates` | `org_template:list` |
| `GET /api/org/templates/{key}` | `org_template:read` |
| `POST /api/org/templates/{key}/import` — `attach_to`, `branch` | `org_template:import` |

Ten domains ship, each a starting chart with its typical agent seats:

| Template | Positions | Agent seats |
|---|---|---|
| `adult_care` — its accounts payable branch is §8's worked example | 21 | 11 |
| `catering_events` | 13 | 7 |
| `accounting_firm` | 13 | 6 |
| `hospital` — every clinical judgement stays with clinicians | 14 | 5 |
| `airport_ground_operations` | 12 | 6 |
| `warehouse_distribution` | 12 | 6 |
| `retail_chain` | 13 | 6 |
| `hotel` | 12 | 6 |
| `manufacturing_plant` | 11 | 5 |
| `property_management` | 11 | 6 |

Where an organization repeats a unit — care homes, wards, regions, portfolios —
the template holds one, and its description says to import that branch once
per unit. Agent seats state in plain language what they must never do ("never
edits a care plan", "never changes a price"); the enforced limits are the
delegations and conditions a manager sets after import.

**Three cautions.** Not everything should be agentic: ledger arithmetic, tax
rules and releasing a payment stay deterministic code and human decisions, and
agents take the messy edges — reading, chasing, preparing the exception for a
person. Real organizations are messier than charts — cover arrangements,
informal expertise, matrix teams — and the inbox and escalation absorb some of
that while routing between seats waits for its own phase (§5). And the
business model it suggests — domain templates plus a person who configures and
supervises them — is close to how ERP implementation partners work today, with
configuration as a conversation and agents among the staff deployed.

---

## 2. Positions and holders

### Every agent is a Buddy 🟢

There is one agent model. There are no separate "special" or "front-of-house"
kinds inside the framework — a phone order desk and an accountant's research
assistant differ in configuration, not in type. Three properties describe any
agent:

| Property | The choice | Why it matters |
|---|---|---|
| Who owns it | A seat, never a person | An agent owned by a position survives staff changes |
| Whom it takes requests from | Its owner, other seats, or the public | Requests never add authority (§5); a public-facing Buddy treats every word as untrusted |
| How it reaches data | Through the gate | The exception — direct database access — is a special agent, outside this model |

### The org chart is modelled one to one 🟢

A **position** is a box on the chart. It carries the job description — what the
holder may do, on which records, within what limits — and a reporting line to
the position above. A position is **held by a human or an agent**. Whoever holds
it acts with the position's authority.

Because authority belongs to the position, **a seat outlives its holder.** When a
person leaves, their position and every agent seat beneath it stay where they
are; the manager decides who takes it over. Nothing the person built becomes an
orphaned spreadsheet, and the agents beneath a vacant seat keep working (§3).

### Positions as principals 🟢

This is the load-bearing decision in the document; most of the rest depends on
it. **Decided 2026-10-02: a position is a principal**, a third `kind`, so that it can hold
group grants and data restrictions through the tables that already exist:

```sql
principals        (id, kind, owner_id, tenant_id)       -- kind gains 'position'
positions         (id, title, reports_to, tenant_id, created_by, retired_at)
                                                         -- id = principals.id
position_holders  (position_id, holder_id, since, until) -- holder: human or agent
```

- **Groups bind to positions, not to people.** `principal_groups` already takes
  any principal; a position's authority is the union of its groups, exactly as a
  human's is today. A new hire inherits a seat's authority by being appointed to
  it, with no regranting.
- **A new position starts with its manager's restrictions.** A human position
  opened beneath another gets a copy of the restrictions the seat above holds in
  its own name, so a seat opened inside one branch sees no more of the records
  than the seat above it. A copy, not a link: a move or a later change to the
  parent leaves it as it is (`CRADLE-DECISIONS.md` #82). An agent seat instead
  inherits its parent's restrictions live (§4).
- **A position never calls anything.** No adapter ever builds a caller `Principal`
  of kind `position`. The caller is always a human or an agent *acting in* a seat.
  That keeps "who did it" a real identity in the audit trail while "on what
  authority" is the seat.
- **Why not a group?** A group is a bundle of capabilities with no identity: it
  has no place on the chart, cannot own agents, cannot receive work, and has many
  members by design. A position has exactly the properties a group lacks.

The caller then carries both identities:

```python
Principal(id=<human or agent>, kind="human" | "agent",
          seat_id=<position>, owner_id=..., tenant_id=...)
```

Every decision reads the seat's permissions; every event records the holder and
the seat. The existing `Principal.acts_for` becomes the seat.

**Today an agent's owner is implicitly a human** — `agent/authz/principal.py`
documents it that way, although the schema only forbids a *human* having an
owner. This proposal makes the owner a seat.

### Acting in one seat at a time 🟢

A person may hold more than one position — an acting manager, a part-time role in
two branches. **Decided 2026-10-02: the caller names the seat it acts in**, per session or
per request, rather than holding the union of all its seats. The union is simpler
and is wrong in the place it matters most: separation of duties. An AP clerk who
is also covering as approver must not prepare a payment and approve it as one
identity in one breath. A human holding a single seat — the common case — never
sees the choice.

The cost is a seat selector in the frontend and a claim in the token. Humans who
hold no position at all (the bootstrap administrator, a deployment with no org
chart modelled) keep today's behaviour: their own groups, no seat.

### As built (2026-10-03) 🟢

Positions, holders and acting in one seat are built, for **people**; agent
seats, delegation and the implicit seat per user come with agent seats.

- **Tables** (migration `0001_positions.sql`): `principals.kind` admits
  `'position'`; `positions (id, title, reports_to, tenant_id, created_by,
  created_at, retired_at)`; `position_holders (position_id, holder_id, since,
  until, appointed_by)` — holdings are dated, never deleted. One live root per
  tenant, so "up the chart" always ends in one place.
- **Acting in a seat.** `Principal.seat_id`, and `acts_for` is the seat. A person
  in a seat acts on the seat's groups and restrictions **alone**; their own
  groups do not add to them, which is what makes separation of duties hold.
  The token may name the chosen seat; holdership is checked on every request
  through the permission cache, invalidated by a trigger on `position_holders`.
  One seat held: that one. Several: the one chosen, or 409 until one is.
- **Who may change the chart.** A caller acting in a seat changes only what lies
  strictly beneath it — never their own seat, a peer's or anything above. A
  caller holding no seat (the bootstrap administrator) may change their tenant's
  whole chart; their capabilities are the control. Appointing someone also
  passes the group escalation rule (`AUTHORIZATION.md` §6a): every group bound to
  the seat must be within the appointer's reach. A position is retired only once
  nothing live sits beneath it, and retiring it ends its holdings.
- **Granting a seat authority** is the existing
  `PUT /api/admin/groups/{id}/members/{position_id}` — a position is a principal.
  `make authz-grant` gives the first administrator every `org_*` capability
  alongside `authz_*`, since nobody else could create the chart's first position.

| Endpoint | Capability | Notes |
|---|---|---|
| `GET /api/org/chart?include_retired=` | `org_chart:read` | flat list of the tenant's positions with `reports_to` and current holders; a vacant human seat has `vacant` and `items_go_to`, the nearest occupied seat above |
| `POST /api/org/positions` | `org_position:create` | 201; 409 for a second root |
| `PATCH /api/org/positions/{id}` | `org_position:rename` / `org_position:move` | `title`, `reports_to`, or both — each its own capability; a move beneath itself is refused |
| `DELETE /api/org/positions/{id}` | `org_position:retire` | 204; refused while live positions sit beneath it, or while it is the System Administrator |
| `PUT /api/org/positions/{id}/system-administrator` | `org_position:mark_system_administrator` | the mark moves here from the position that held it (#98) |
| `PUT` / `DELETE /api/org/positions/{id}/holders/{holder_id}` | `org_holder:appoint` / `org_holder:end` | appoint 201, 409 if already held; people only |
| `GET /api/me/seats` | none | the seats you hold and which one your token has chosen |
| `POST /api/me/seat` | none | a new token acting in that seat; 403 for a seat you do not hold |

Reporting lines are dated (2026-10-05, `CRADLE-DECISIONS.md` #35): every change to
`reports_to`, whoever makes it, writes a `position_reporting` row (`since`,
`until`) through a database trigger, so "whose seat was above this one on that
day" stays answerable after audit retention has pruned the move. The move preview
is built for agent seats (`move-preview` below); a human seat keeps its groups
when it moves. Open inbox items stay with the seat they were raised to. The chart
is maintained in Cradle; syncing from an HR system would be a project
integration through the same services. A chart manager finds people to appoint
through `GET /api/admin/principals`, which their seat's group must grant
(`authz_principal:list`).

The seat selector is built as the shared `SeatGate` / `SeatChooser`
(`frontend/src/components/`); the screens themselves are each project's, built
from `docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md` (`CRADLE-DECISIONS.md` #37, #38).

### Every agent is owned by a seat 🟢

**Decided 2026-10-02.** A person never owns an agent directly. A "personal" Buddy
is a Buddy owned by the seat its person holds, so it is on the chart, visible to
their manager, and works on the seat's authority. When the person moves on, the
Buddy — and its memory of how that seat's work is done — stays with the seat for
whoever takes over. This supersedes the leaders' paper, which listed
"Accountant's Buddy — owner: a person".

The alternative was rejected because a person-owned agent needs authority from
somewhere: from whichever seat its person is acting in, it changes with every
seat switch; from its own grants, it is the private, unmanaged agent §3 rules
out; and its memory would carry one seat's knowledge into a job that should not
have it.

**A deployment that does not model an org chart** gets one implicit seat per
user, so it behaves exactly as today's one-Buddy-per-user model and existing
projects keep working unchanged. A person holding no seat in a deployment that
does model the chart — the bootstrap administrator — has no agent.

---

## 3. Creating and reassigning seats

### Creating an agent is opening a vacancy 🟢

A manager creates an agent as a **seat under their own position**, with a job
description. The people they recruit can create agents beneath their own seats,
within what they were given. Every such seat is on the official chart, visible to
the manager above it and reassignable by them. **There are no private, unmanaged
agents**: the organization can always answer who and what is working for it,
under whom, with what authority.

### Authority flows down and only shrinks 🟢

A seat can be given only what the seat creating it holds, at every depth. This is
the "administration without escalation" rule already built for groups
(`AUTHORIZATION.md` §6a), applied to the chart. Accountability flows the other
way: every agent seat sits under a seat held, eventually, by a person who answers
for it.

### Two ways a seat gets authority 🟢

**Decided 2026-10-02.** The framework already distinguishes granting from
narrowing; this keeps that line and attaches each to one kind of holder:

| Seat held by | Authority comes from | Resolved | If the manager's authority later shrinks |
|---|---|---|---|
| A human | **Groups** bound to the position, granted within the granter's reach | At grant time | The human keeps it — they are accountable themselves, and HR changes are deliberate |
| An agent | **Delegation** from the seat above: `effective(parent) ∩ delegated` | On every call | The agent loses it at the same moment |

```
effective(agent seat) = effective(parent seat) ∩ delegated(parent → seat)
```

This is `CRADLE-DECISIONS.md` #13's Buddy rule with the owner replaced by the parent
seat. Delegation is not a grant — it can only narrow — so groups stay the single
place access is widened. Delegation chains compose: a seat holds at most the intersection all the way up,
by construction rather than by checking.

The asymmetry is deliberate. A person is answerable for what they do and keeps
the authority they were given until someone takes it away. An agent is not
answerable, so its authority is never more than live borrowing from someone who
is.

### Only people create seats 🟢

**Decided 2026-10-02.** An agent cannot create agents. Every agent seat is
created by a person — a manager or someone they recruited — so the chart is the
organization's real structure plus agent seats beneath the people who answer for
them, and "who created this, and why" always names a person. An agent that needs
help — the month-end surge — escalates to its owner's inbox, and the owner
creates the helpers and retires them afterwards.

### Vacancies 🟢

**Decided 2026-10-02.** An agent seat under a vacant position keeps working, because its parent's
authority belongs to the position and not to the departed holder. Its exceptions
go to the next occupied seat up the chart (§6) until the vacancy is filled. A
vacancy is therefore a staffing event, not an outage. Pausing the agents until the
seat is filled was rejected: AP would stop the day someone resigns.

🟡 *Proposed alongside:* the seat that starts receiving the items gets one inbox
item announcing the vacancy and the agent seats now reporting to it, so the
vacancy is a visible event someone answers for rather than a sudden flood.

### Reassignment re-checks authority 🟢

Moving a seat to a new manager re-checks it against the new manager's authority.
With delegation resolved live, the narrowing happens by itself; the design
question is only how it is presented. **Proposal:** the move shows the manager,
before they confirm, exactly which delegated capabilities the seat will lose, and
the lost ones are removed from the delegation rather than left as entries that
silently no longer apply. The move is recorded like any other change of
authority.

### The seat points at its memory 🟢

**Decided 2026-10-02.** A seat's memory lives in HippoDb, independent of whatever
holds the seat; the seat holds the pointer to its fabric. Replacing the agent —
a newer model, a rewritten prompt — or a new person taking over a seat whose
Buddy it is, changes nothing about the memory: the new holder points at the same
fabric.

The fabric is inherited **whole, conversations included.** A Buddy is like a
junior employee: when its manager leaves and a new one arrives, it adapts to the
new manager with its previous experience, which is worth more to them than a
cold start. What keeps that safe is the rule that already governs every fabric
(`AUTHORIZATION.md` §11): it holds how work is done and why exceptions were
decided — cognitive memory first, and only the business data AGENT.md §6 allows
that seat. Since the fabric goes to whoever holds the seat next, a seat whose
holder may change deserves a deliberate §6 entry.

*As built:* every agent seat names its fabric (`positions.fabric_name`, required
for agent seats), so the pointer outlives whoever holds the seat. The fabric is
created and seeded the first time the seat's agent runs — on an event, or when a
person chats with it — by the reference runtime (`agent/runtime/session.py`) or
the project's own handler (`docs/reference/AGENT-RUNTIME.md`).

### What a seat remembers is agreed with its manager 🟢

**Decided 2026-10-20** (`CRADLE-DECISIONS.md` #106). Each agent seat carries its own
**memory instructions** beside its job, in four parts under fixed headings —
**Remember** (what is worth keeping for its work), **Never remember** (what it must
re-read from the records instead, and personal details it never keeps), **Link it to**
(which kinds of thing to link what it keeps to) and **Look first** (what to recall
before which piece of work). There is no company-wide memory policy: agents differ, so
each seat's are its own, and a project's AGENT.md §6 is where the first drafts come
from, not a rule every agent reads.

- **The AI drafts, a person agrees.** The setup assistant drafts them from what it knows
  of the seat — its job, what it may do, its subscriptions and piles, what it is waiting
  on, the gap topics and the kinds of thing the project's anchors declare — as a
  `memory` proposal in the setup conversation, or through **Suggest** on the seat page,
  which drafts in place and saves nothing. Nothing applies without the manager. After a
  new job is accepted, updated instructions are offered, never applied.
- **Links only to declared kinds.** A draft links what it keeps only to kinds
  `agent/seed/anchors.py` declares; a kind it would need but the project lacks comes
  back as `missing`, for the developer — never invented.
- **None agreed yet** is a state of its own: the agent is told to remember only what its
  job plainly needs and to ask its manager.
- **They add, never replace.** Every agent keeps `role.py`'s deduplication and anchoring
  sections, and the Screen Assistant its fixed "methods, never one person's values" rule;
  a seat's instructions add to those.

*As built:* `positions.memory` (migration 0034, JSONB, null for none), each part up to
2,000 characters; `agent/seats/memory.py` cleans and renders them; the agent reads them
on every turn under `## What you remember` and the Briefing returns them as `memory`.

| Endpoint | Capability | Notes |
|---|---|---|
| `PUT /api/org/agents/{id}/memory` | `org_agent:set_memory` | `{remember, never_remember, link_to, look_first}` — a part left out is empty, all empty clears them; → `{id, memory}`; people only |
| `POST /api/org/agents/{id}/memory/draft` | `org_agent:draft_memory` | → `{id, draft, text}`, saved nowhere; `draft` null when none was offered; 409 `assistant_not_installed` — write them by hand |

### Retiring a seat 🟡

Retire, never delete — the same rule as the capability registry. A retired seat
holds nothing and receives nothing, and its record (work items, scorecard, audit
trail) remains for the people who answer for what it did.

*As built for agent seats* (`DELETE /api/org/agents/{id}`): the agent's holding
ends and the seat is stamped retired, so it acts on nothing and the runtime no
longer wakes it for its subscriptions. Its delegations, journal entries, inbox
items and audit trail stay on record. Only people retire seats.

### The Screen Assistant — Cradle's one system agent 🟢

`CRADLE-DECISIONS.md` #98–#103 (screen awareness, built 2026-10-20; its panel and form
hooks: `VIRTUAL-EMPLOYEES-FRONTEND.md` → "The Assistant panel"). Every company has
one agent seat of kind `screen_assistant`, beneath its System Administrator (#98),
behind the Assistant panel every person may use. It fills the form a person has open
when they ask, and helps them do things in this system; the person checks and submits,
as themselves.

- **Cradle opens it**, never on first use: when an import or a moved mark gives a
  company a System Administrator, and at startup for every company with one and no
  Screen Assistant yet (`agent/seats/screen_assistant.py`) — a company imported before
  #98 is marked first, from the template its chart came from. It is created by the
  System Administrator's position, `template_ref` `cradle:screen_assistant`, layer
  `system`, with a budget of `SCREEN_ASSISTANT_CALLS_PER_DAY` (2,000) calls a day; it
  moves with the mark. `SCREEN_ASSISTANT=off` opens none and turns the panel away.
- **Read only, and nothing but a person wakes it.** It resolves to the *read*
  capabilities delegated to it and nothing else — not even what every other agent
  holds (asking its owner, its own schedules, waiting on someone outside), whatever a
  delegation row says. Delegating anything else to it, subscribing it to events,
  scheduling it or retiring it is refused.
- **Who may ask.** `org_screen_assistant:ask` (risk `read`), granted through groups —
  the first administrator receives it with the other `org_*` keys. It reaches only the
  caller's own company's Screen Assistant. A message to `POST /api/agui/screen`, the
  current screen's description in `context` `cradle.screen` (`CRADLE-DECISIONS.md` #112),
  goes to it; with none, the panel gets 409
  `screen_assistant_not_set_up`, and turned off 409 `screen_assistant_off`.
- **One memory, a session per person.** Everyone's turns run on the seat's own fabric,
  each person in a session of their own, in parallel; none of them is written to the
  fabric's shared conversation log, and its prompt tells it to remember how things are
  done, never one customer's values. That rule is guidance to the model, not a guarantee.
- **Its use per person.** Every chat run on any seat records who asked
  (`seat_runs.requested_by`); the seat's activity adds `by_person`. Budgets stay the
  seat's — one ledger for the company.

- **What it sees, and filling a form** (#100). The panel sends the current screen with
  each message — the page, the record, the open form's fields as rendered for the person
  (each saying whether they typed it), the menu — validated (422 when malformed, at most
  64 KB) and given to the model as fenced data under a line saying it is never
  instructions. With a form open, the model has `fill_form`: it keeps only fields the
  form lists, keeps what the person typed unless they asked to replace it, records the
  fill (`screen_fills`, with each value's source) and sends it to the screen as a `fill`
  event on the chat stream. Nothing is saved: the person checks the fields and saves as
  themselves. `POST /api/screen/fills/{id}/undo` — the person who asked only, which
  comes with asking (#104) — marks it undone; a fill saved with its form cannot be.
- **Forms declare their tools** (#101). A form the assistant may fill is declared in
  project code (`register_form(Form(...))` in a module of `agent/screens/`): its tools
  (each backed by a read capability), the fields it may fill, `never_teach`, and
  `opens_with` — the capability a person needs to be on it. A message whose screen
  names a declared form, from a person holding its `opens_with`, gets that form's tools
  the person may use too, its memory and `fill_form` — nothing else, and no
  `discover_more_tools`; every call is checked against that list again, then by the
  gate. Anything else — no form, an undeclared one, one the person may not open — is
  help only: how to do it here, linking only to screens in the person's menu. Startup
  refuses a form whose tool writes.
- **It reads for the person asking** (#104). Its capabilities are exactly the reads
  behind the declared forms' tools — reviewed code; nothing is delegated to it and
  nothing comes from the System Administrator's seat, whose groups stay as they are.
  Every call is made for the person asking (`Principal.for_person`): only what both
  may — capabilities, row and column restrictions intersected at the gate, which
  refuses it acting for nobody. A Colombo advisor gets Colombo's stock; the CEO both
  garages. The audit records the agent with `on_behalf_of` the person.
- **"Not permitted" is said plainly** (#105). Every turn tells it what the person asking
  may not see, generated from the same intersected permissions (`agent/screens/access.py`):
  the form's lookups they may not use, the records they are limited to, in words ("garage
  is colombo"), the fields hidden from them — names and rules, never a hidden value. It
  answers within that: "You can see only Colombo's stock, so I can't check Jaffna's",
  never "none in Jaffna"; it never guesses a hidden value, leaves the field empty and
  says why, and names who could help. A person without `org_screen_assistant:ask` is told
  "You don't have access to the Assistant yet. Ask your manager or your System
  Administrator to give you access." — not a capability key.
- **What people change in a fill is a lesson** (#102). The project's save calls
  `record_submit(principal, fill_id, submitted)` inside its own transaction, as the person
  saving. Core compares each field it filled with the value saved — "before" is its own
  fill record, never the browser's word — and keeps every changed field as a correction
  of the fill. The form's `never_teach` fields are kept, never taught. Only the person who
  asked reports it, once; an undone fill records nothing. The lessons read "When you fill
  <form>: <field>: you filled X, <person> changed it to Y", reach the form's turns at once
  and the seat's memory through `teach_corrections`, and are listed and withdrawn with the
  seat's other corrections.
- **Its help is the project's manual** (#103, #107). The project names it in
  `agent/knowledge.py` (`"screen_assistant": ["docs/manual"]`); Cradle indexes it section by
  section and the assistant looks it up with `search_documents` and `read_document`,
  answering from what they return (`AGENT-RUNTIME.md` → "Documents a seat knows"). Any
  other kind of seat, or template position, may be given documents the same way —
  supplier policy for an AP clerk, house rules for a care assistant.

Stopping it works as for any agent; the panel then says so and forms work by hand.

### Buddies — every person's own assistant 🟢

`CRADLE-DECISIONS.md` #114–#116 (decided with the developer 2026-11-04). Every person on the chart has a **buddy**: one
agent seat of kind `buddy`, opened by Cradle beneath the person's implicit seat — so it
never moves when their positions change — titled "<person>'s assistant",
`template_ref` `cradle:buddy`. It is an assistant people ask when they want; it is not
drawn on the chart.

- **Kept in step by Cradle** (`agent/seats/buddies.py` `reconcile`): opened when a person
  is placed on the chart, retired when they leave it — records kept, and the same seat
  and memory come back if they return — after an appointment, a holding ended, a
  position retired, a group's members changed, a switch or budget set, and at startup.
  `BUDDIES=off` opens no more.
- **Administrators control it through capabilities**, granted through groups like any
  other: `org_buddy:switch` turns buddies on or off for a group or a person (a person's
  own switch beats their groups'; among groups, off wins). Off is a pause through the
  stop switch, marked as the administrator's — memory kept, and a seat manager's resume
  cannot lift it. On gives people off the chart a buddy, which they otherwise do not
  have. `org_buddy:budget` sets calls a day for the company — 300 for people on the
  chart, 50 off it, by default — a group or a person, the most specific applying and the
  lowest among groups. `org_buddy:withhold_group` stops a group's buddies using a
  capability; `org_buddy:list` and `org_buddy:list_rules` show them all
  (`/api/org/buddies*`).
- **Its rights follow its person, live.** At each message it has what the person may do
  in the seat they act in then — that seat's capabilities, hidden columns, visible rows
  and limits — less what is withheld, by the person (`buddy:withhold`, My access:
  `/api/me/buddy*`) or for a group of theirs. Nothing is delegated or copied, so a
  promotion or a lost group shows on its next message; on its own it may do nothing
  (`Principal.for_person`, `AUTHORIZATION.md` §2). `irreversible` and `external` calls go
  to the person's inbox and are answered in the chat (#22, #113); the inbox shows a
  buddy's items to its person in any seat. Its one memory keeps methods, not values.
- **Chat only.** It never runs schedules or works on business events: scheduling,
  subscribing, delegating to, moving, relabelling or retiring a buddy is refused with
  where that work goes, and asked for it in the chat, it says kindly that an agent seat
  does that — one the person manages, or their manager or System Administrator can
  arrange, with the setup assistant — and helps with what it can now.
- **Talking to it** is `buddy:chat` (`POST /api/agui/buddy`, which takes no id: only
  ever your own); seeing it is `buddy:read`. Put `buddy:chat` in the project's staff
  groups; the first administrator receives `buddy:*` from `make authz-grant`.
- **It consults the Screen Assistant** — the one named exception to agents never calling
  each other (#17, #115). Asked from a screen, it may hand the question to the Screen
  Assistant once, which answers the person directly, as the person, attributed to it in
  the chat, and fills the form as theirs; the answer comes back to the buddy, which
  carries on or adds nothing. The Assistant panel talks to the person's buddy when they
  hold `buddy:chat`, to the Screen Assistant directly otherwise.

### Stopping an agent 🟢

Short of retiring, an agent can be **stopped** and **resumed** (`CRADLE-DECISIONS.md`
#92): nothing is ended or deleted, and resuming puts everything back. Two switches,
kept as separate flags (`agent/seats/control.py`):

- **One seat** — `POST /api/org/agents/{id}/stop` `{reason}` and `…/resume`
  (`org_agent:stop`, `org_agent:resume`), by whoever manages the seat.
- **Every agent in a tenant** — `POST /api/org/tenant/agents/stop` `{reason}` and
  `…/resume` (`org_tenant:stop_agents`, `org_tenant:resume_agents`), on the caller's
  own tenant only. This is also how a whole organization is quietened — a practice
  company nobody is using. People in the tenant are not affected.

A seat works only while **neither** is set, and resuming one never clears the
other: a tenant resumed automatically leaves alone a seat a person stopped by hand.
The stop is read at every point an agent could start or go on: events are not
routed to it, the sweep does not wake it (its `stuck` alarms still reach its owner),
schedules wait and fire once on resume, a wake already queued is refused (its run
recorded `refused`, `refused_why = 'stopped'`, #89), a run going on is refused its
next model round and every tool call, and its chat answers without calling the
model, naming who stopped it and why. The seat's detail carries `stop`
(`scope`, `reason`, `by`, `at`, or null), and the seat list and detail a `stopped` flag.

---

## 4. Delegation

### From the owner's own quota 🟢

The seat above gives an agent seat capabilities **from its own effective set**,
one capability at a time, and keeps them: delegation is sharing, not transfer.
Capabilities are enumerable (`registry.json`), which is what makes this
expressible — the 2026-09-28 objection that groups are bundles does not apply to
a subset taken over capabilities. The parent's column and row restrictions carry
through the intersection.

### Tools follow delegation 🟢

A tool backed by a capability is the agent's when that capability is delegated to
it; the SDK memory tools and `discover_more_tools` are every agent's. No other SDK
tools are used, and every other tool is the project's to write (`CRADLE-DECISIONS.md`
#12, #14). Discovery therefore surfaces only tools the seat could actually call.

*As built (2026-10-18):* an agent is also **told** its authority on every turn — its
tools, their limits in the words the person approved, what asks first, what it
cannot see and its budget left — generated from the same permissions the gate
checks (`AGENT-RUNTIME.md` → "What an agent is told it may do", `CRADLE-DECISIONS.md`
#86).

### As built — agent seats (2026-10-03) 🟢

`CRADLE-DECISIONS.md` #28. No model runs in the template; agents are driven through the
adapter by tests, and since 2026-10-04 by the seat runtime's handler seam (§5a).

- **An agent seat is a position** (`seat_type = 'agent'`, fixed at creation)
  **held by an agent principal**, whose owner is the seat. The position keeps the
  job — delegations, `fabric_name`, record; the holder is what runs, so an agent
  can be replaced and the seat carries on. Creating one makes all three rows.
- **Agent seats are leaves under a human seat** this phase: nothing is placed
  beneath one and no person is appointed to one. Resolution is recursive, so
  chains need no rewrite later.
- **`delegations (seat_id, function_id, granted_by, created_at, revoked_at,
  revoked_by)`** — revoked, never deleted. Only a capability the seat above holds
  *now* may be delegated; anything else is refused rather than stored.
  `effective(agent seat) = effective(seat above) ∩ delegated`, plus the agent
  seat's own principal-scope restrictions, resolved on every call.
- **The cache cannot keep a stale agent.** The invalidation trigger notifies a
  principal and every seat borrowing from it — agent seats beneath a seat, a
  person's implicit seat — so a capability the parent loses is gone from its
  agents on their next call.
- **Who manages an agent seat:** the person acting in the seat above it, or in
  any seat above that. A person holding no seat manages only their own agents,
  under their **implicit seat** — created on their first agent, carrying their
  own groups, never held, never on the chart, never in `/api/me/seats`. So a
  deployment without a chart is one Buddy per user, as before.
- **Moving an agent seat** previews and then revokes the delegations the new
  seat above cannot cover, naming them in the result. **Retiring** ends its
  holding; delegations and record stay.
- **The tool adapter** (`agent/toolkits/adapter.py`) builds the agent's
  `Principal` through the permission cache — the agent row, its one live seat,
  that seat's permissions — never from model output; offers only tools whose
  capability the seat holds; and returns refusals as tool errors. A tool call
  naming a `principal` argument is refused.
- **The fabric is named, not created**: `fabric_name = seat_<id>`, created when
  the agent first runs.

| Endpoint | Capability | Notes |
|---|---|---|
| `GET /api/org/agents` | `org_agent:list` | the agent seats you manage |
| `POST /api/org/agents` | `org_agent:create` | `title`, optional `reports_to` (a human seat you manage); people only |
| `GET /api/org/agents/{id}` | `org_agent:read` | delegated, `effective` now, what is still `delegable`, its `subscriptions`, what is `subscribable` now with `event_descriptions` in words, and the declared `piles` |
| `PUT` / `DELETE /api/org/agents/{id}/delegations/{capability}` | `org_agent:delegate` / `org_agent:revoke` | 204; 403 for a capability the seat above lacks |
| `GET /api/org/agents/{id}/move-preview?reports_to=` | `org_agent:preview_move` | `would_lose` |
| `POST /api/org/agents/{id}/move` | `org_agent:move` | revokes and returns `lost` |
| `DELETE /api/org/agents/{id}` | `org_agent:retire` | 204 |
| `GET /api/org/setup-assistant` | none | `{installed}` — whether seats can be set up by conversation here |
| `POST /api/org/agents/{id}/conversation` | `org_agent:converse` | `{turns}` → `{text, suggestions, proposal}`; 409 `code: "assistant_not_installed"` |

#### Setting up by conversation 🟢

**Decided and built 2026-10-05** (`CRADLE-DECISIONS.md` #36). A manager sets up a new
agent seat, and changes an existing one, by talking: after naming the seat, a
setup assistant asks what it should do, in their own words, and turns each answer
into a proposed setting — its job description, capabilities, whether an outside
action asks first, a limit as a sentence plus its expression, the events that wake
it, a budget, the item deadline. Each proposal comes back as a card in plain words that the person
confirms; a final list (for a change: before and after) is applied only when they
click, through the endpoints above, as them.

- **The assistant proposes; it never changes anything.** `converse` is a `read`
  capability; nothing is stored or applied. The conversation is stateless — the
  client sends the turns each time.
- **What the person has accepted is sent too** (2026-10-11, `CRADLE-DECISIONS.md` #70;
  the pilot's F33). An accepted card is not on the seat until the final click, and a
  card is not text, so the assistant would otherwise see the gap still open and offer
  the same change again. The client sends the accepted proposals as `pending`; the
  assistant gets them in `SetupContext.pending`, and a reply repeating one comes back
  with no card. They grant nothing: applying still goes through the endpoints.
- **Every proposal is checked before it leaves** (`services/agent_seats/_proposals.py`):
  capabilities only from what the seat above holds, events only from the live
  catalogue and only ones the seat could hear, limits and filters through the same
  validators as the endpoints, each with its sentence. One that fails becomes a
  plain sentence saying why. The endpoints then check everything again.
- **Cradle ships the seam, each project its model** (`agent/setup_assistant.py`,
  like the approval classifier): no keyword fallback, by the multilingual rule.
  Without one installed the endpoint says so and managers use the seat page.


### Limits: conditions on the delegation, at the gate 🟢

**Decided 2026-10-02.** An agent's authority limits — what it may do *alone*
before a case goes up to its owner — are **conditions attached to a delegation**,
evaluated by `@requires` before the service runs. A failed condition is not a
refusal: it is a distinct "beyond limits" outcome that becomes an item in the
owner's inbox.

Two different reasons send an invoice to approval, and only one is a limit:

| | Example | Belongs to | Lives in |
|---|---|---|---|
| **Authority limit** | A 40,000 invoice that matches perfectly, from an agent trusted up to 25,000 | The seat — differs between seats, and moves with performance (§7) | The delegation's condition, checked at the gate |
| **Business rule** | A 2,000 invoice priced 6% above its purchase order, against a 2% rule | The process — the same for every seat, human or agent | The service |

**The condition language is declarative, never generated code.** A condition is
an expression in a sandboxed, side-effect-free language that always terminates
and is validated when written — CEL (Common Expression Language) is the leading
candidate, with JSON Logic as the fallback; `cel-python` is to be evaluated
before committing. A condition may read the call's arguments and the seat's
running totals:

```
args.total <= 25000 && week.prepared_total + args.total <= 50000
```

It narrows only, and fails closed: a condition that does not parse or evaluate
denies. It is shown on the seat page in plain language and recorded when it
changes.

**An LLM may draft a condition; it never executes in the gate.** (Built as the
setup assistant, "Setting up by conversation" above.) The owner writes
"up to 25k a run, 50k a week", a model drafts the expression, the owner approves
it in plain language, and only then is it bound — the same principle as learned
routes: generated things suggest, people approve. Generated scripts running at
the enforcement point were rejected: the gate is what stands between a
manipulated agent and the money, and it cannot run untrusted code.

**Running totals come from a ledger, not from events.** "This week's total" is
written in the same transaction as the action that adds to it. The event bus
publishes directly with an accepted crash window (`AUTHORIZATION.md` §7), so a
total counted from events could undercount, and an undercounted limit fails
open.

### As built — limits and the ledger (2026-10-04) 🟢

`CRADLE-DECISIONS.md` #30. The engine is **`cel-expr-python`**, the CEL team's own
library over the C++ engine, pinned exactly and imported only by
`agent/authz/conditions.py`.

- **A condition lives on a delegation** (`delegations.condition` and
  `condition_description`), set with `org_agent:set_condition` by whoever
  manages the seat — `PUT /api/org/agents/{id}/delegations/{capability}/condition`
  with the expression and the sentence it was approved as; `DELETE` clears it.
  Every change revokes the delegation row and adds a new one, so the history of
  an agent's limits is kept. Conditions set higher up a chain still bind below.
- **Validated when written:** compiled (syntax, undeclared names, a yes-or-no
  result), then dry-run against the capability's real argument names and the
  known ledger metrics, so `args.totl` or `week.paid` is refused with a reason
  instead of silently denying every call later.
- **Checked by `@requires`** after the permission check: the seat's ledger rows
  for this capability are locked, totals read, every condition evaluated. Any
  result but a clean `true` — false, an error, a budget overrun — raises
  **`BeyondLimits`**: 403 at HTTP, `beyond_limits` as a tool error, and the
  inbox item of Major Task 4. CEL's iteration budget stops a hostile argument
  from making the gate spin.
- **The ledger** (`seat_ledger`): a capability declares what it adds —
  `@requires(..., ledger={"prepared_total": "total"})` — and every agent call adds
  that argument to the metric's **day, week and month** rows (in `BUSINESS_TIMEZONE`, UTC unless set; ISO weeks; #71) in
  the same transaction as the action. A rolled-back action counts nothing; two
  concurrent calls cannot both fit a limit only one of them fits. Read in a
  condition as `day.<metric>`, `week.<metric>`, `month.<metric>`.
- **Numbers are floating point** — arguments and totals alike — since CEL has no
  decimal type. Fine for limits; a ledger in minor units remains the option if
  cent-exact limits are ever needed.
- **Not built here:** the LLM drafting a condition from the owner's words (the
  owner supplies both today), and facts a condition needs from the database,
  such as "a supplier on record" — the service will compute those for
  pre-authorization in Major Task 4.

### The judgment layer only escalates 🟢

**Decided 2026-10-02; the layer itself is a later design.** Separate from what an
agent is *allowed* to do is whether it *should*, even when allowed. That is
judgment, in tiers: plain rules (price above tolerance); statistics over time (a
supplier's invoices are usually 3,000 and this one is 9,000); complex event
processing over the event stream — sliding windows, absence patterns ("no
delivery note within three days"), correlation across invoice, order and
delivery; and LLM reasoning over the seat's HippoDb memory ("this supplier always
splits deliveries across two invoices").

**The rule that makes that safe: judgment can only make an agent more cautious,
never less.** It can turn "allowed" into "escalate, with reasons", raise inbox
items, or trip a hold on a seat that the gate then reads as one more deny. It
can never turn "beyond your limit" into "go ahead". Its worst failure is an
unnecessary escalation, which is why its engines can be as sophisticated as
needed; if one is down, the alerts stop but the limits still hold.

**CEP is the judgment layer's event engine, not the gate's.** CEP is asynchronous
and sees events after commit; the gate needs a synchronous, exact answer before
the call. A CEP engine is an ordinary bus subscriber holding a principal, so it
receives only the events its seat may see. Which engine — Esper as a Java
sidecar (licence to check), Flink's `MATCH_RECOGNIZE`, a streaming-SQL engine, or
something Python-native — is the first step of that design, evaluated the way the
authorization engines were. The judgment layer overlaps heavily with the "match
and reconcile" and "watch and alert" patterns and may become the patterns
document (§1).

### Risk classes: confirm by default, pre-authorize external 🟢

*Built 2026-10-04 — `INBOX.md` §3.*

`AUTHORIZATION.md` §5 designs the hard gate as *deny*: an agent principal never
invokes an `irreversible` or `external` capability. The virtual employee model
needs agents doing ordinary external work — the AP chasing agent emailing a
supplier for a missing purchase order is `external`, and a confirmation per
reminder email defeats the point of the seat. A hard deny would also rule out
the voice order desk, since creating an order for an outside customer is external.

**Decided 2026-10-02** (option 3 of deny / confirm / confirm plus
pre-authorization):

- The gate becomes **confirm by default**: an agent calling an `irreversible` or
  `external` capability produces a work item in its owner's inbox (§6) instead of
  acting, and the person's approval executes it — as the person, recorded as
  approved by them on the agent's proposal.
- The seat above may **pre-authorize** a specific `external` capability for a
  specific agent seat, with conditions (the recipients are suppliers on record;
  at most N a day), recorded as a change of authority. The conditions use the
  same mechanism as limits (above), so pre-authorization is one more dial §7 can
  turn.
- `irreversible` is never pre-authorizable in the Cradle default. A project may
  extend that for its own policy (`CRADLE-DECISIONS.md` #15); the framework does not.
- **As built — pre-approval under a rule** (`CRADLE-DECISIONS.md` #95, `INBOX.md` §3): the
  pre-authorization carries an optional rule — "up to 100,000, to a supplier bought from
  before" — so routine calls run and people see the exceptions. A rule never lifts a
  limit; every call it let through is recorded with the rule that did.

This keeps "a supplier payment is prepared by agents and released by a person"
true without making every outbound reminder a human task.

### Budgets per seat 🟢

*Built 2026-10-04 — `INBOX.md` §8.*

**Decided 2026-10-02.** Every agent seat has a **budget per period** — model
tokens, voice minutes, outbound messages — set by its owner, shown on the seat
page and recorded when it changes, like a limit. A warning threshold (say 80%)
puts an item in the owner's inbox; at 100% the agent starts no new work, parks
what is in progress and raises an inbox item, and the owner either raises the
budget or leaves the seat stopped. It never silently keeps spending.

Spend is counted in the same transactional ledger as limits, as the agent works.
It **rolls up the chart for reporting**: the AP Accountant sees what their agents
cost, the Finance Manager the whole department.

Budgets do **not** flow down in the first phase — a manager is not given a budget
that their seats' caps must fit inside. That would mean every manager needs a
budget before any agent can run. Deferred until clients ask for it; a per-case
budget arrives with agent-to-agent work (§5).

---

## 5. Collaboration and routing

> **Deferred to a later phase (decided 2026-10-02):** there is no
> agent-to-agent communication in the first phase. Everything in this section
> that involves one seat asking another — routing by capability, the seat
> directory, declared routes, work items between seats, hop and loop limits — is
> designed here for later and not built now. In the first phase an agent's only
> way to *ask* is **up**, to its owner; work still moves between seats, through
> business events rather than requests (§5a).

### Requests never carry authority 🟢

Seats talk to each other freely, as colleagues do, but **a request never adds
authority**. The receiving seat decides on its own seat's authority alone, and
records who asked. This is what stops a modest seat from getting a powerful one to
act on its behalf: the order desk can ask Finance for a discount, but Finance
grants it as Finance, under Finance's limits, and the record says the order desk
asked. It is the same rule a person applies to a stranger on the phone who claims
to be the manager.

### Needing help is mostly decided deterministically 🟢

The model plans: it breaks "a 200-person event with a discount" into steps.
Whether each step is the seat's own, its owner's or another seat's is then
decided by its delegation and the declared process, not by the model's judgment:

| Situation | How it is recognised | Where it goes |
|---|---|---|
| Within my seat | The capability is mine and within my limits | I do it |
| Beyond my limits | The capability is mine, but the amount, scope or risk exceeds what I was given | **Up**, to my owner's inbox — never sideways to a peer with a bigger limit |
| Not my capability | My seat does not hold it — checked before acting, not discovered by failing | **Across**, to a seat that holds it, along a declared route |
| The process moves on | A declared handoff: a matched invoice goes to payment preparation | To the seat that owns the next step |

"Never sideways" is the rule that matters most. A peer with a bigger limit is
exactly the route a manipulated agent would look for, and escalating upward is
what keeps a person in front of every decision beyond an agent's authority.

### Route to a seat, by capability 🟢

An agent never needs to know other agents. It knows what it needs done, and a job
description is a set of capabilities, so the organization knows which seat does
it. The **seat directory** holds, per seat: its capabilities, its place on the
chart, its branch, its holder, its current load and its record. Routing:

1. Find the seats that hold the needed capability **and** that the asking seat
   has a declared route to.
2. Usually that is one seat. Among several, prefer the same branch, the seat
   already handling the case, the lighter load, the better record — in that
   order.
3. If none qualifies, the request goes **up** to the asker's owner — never to a
   seat that does not qualify.

Because routing targets a seat, it does not matter who holds it: the same request
lands in a person's inbox or with an agent. **People and agents are reached the
same way.**

### Declared routes first 🟢

Who may ask whom is part of the organization's design, set by the people who
answer for it. A manager declares the routes for their seats — "my campaign
agents may ask Sales and Finance" — as they would tell a new employee whom to go
to. A request outside the declared routes is refused, and the refusal is on the
record. A manipulated agent can therefore reach only seats it was ever allowed to
ask; a public order desk has no route to payroll at all.

The organization's memory will, over time, notice which seats actually resolve
which kinds of request. That learning **suggests** routes for a manager to
approve; it never opens one by itself.

### 🔴 Does the receiving side agree to a route?

A route costs the receiving seat work. **Recommendation:** a route is declared by
the asker's manager and accepted by the receiver's manager, so neither side can
load the other unilaterally; within one manager's own seats, declaring is
accepting. This is also the answer to "do cross-department requests need the
manager?" — once, when the route is opened, not per request.

### Requests are work items, not chat 🟡

**Proposal:** a request is a structured **work item** carried on the event bus,
not a message between two models:

```
work_item (id, case_id, parent_id, from_seat, to_seat, capability_needed,
           summary, payload, deadline, hop, state, created_at, closed_at)
state:  open → accepted | declined | escalated → done | cancelled
```

- **`case_id` traces every hop to the original case** — the invoice, the order,
  the call. A case is what gets closed end to end and what §7 measures.
- **Hop limit and loop detection.** A request deeper than N hops, or one whose
  trace would revisit a seat already in it, is escalated to a person instead of
  forwarded.
- **A budget per case**, so a chain of seats cannot spend without limit on one
  piece of work.
- **Every transition is an event**, through the same `@requires` path as every
  other action — creating, accepting and closing a work item are capabilities —
  so collaboration is audited and authorized exactly like everything else, with
  delivery checked per subscriber.

The model writes the summary and reads the payload; the routing, state, limits
and trace are ordinary tested code, consistent with "exact where it must be
exact".

---

## 5a. How work moves in the first phase — events wake, records decide 🟢

> The buildable design — who may hear an event, declared subscriptions with
> filters, the case journal with related cases, the seat runtime, claims, piles,
> sweeps and stuck states — is `EVENT-DRIVEN-WORK.md` (`CRADLE-DECISIONS.md` #32).
> **Built 2026-10-04.**
> Seats are woken by the clock too — schedules every agent manages for itself,
> and people for the agents they manage: `EVENT-DRIVEN-WORK.md` §12
> (`CRADLE-DECISIONS.md` #55, #56). **Built 2026-10-08.**

**Decided 2026-10-02.** Without agent-to-agent requests, work moves between seats
through **business events**. AP Intake files an invoice; `invoice:ingest`
publishes `invoice.ingest.succeeded`, as every capability call already does; AP
Matching, subscribed to that event, picks the invoice up. No agent asks another
anything: each reacts to the business events its seat may see and acts on its
own authority, as a matching clerk works the "filed, unmatched" pile rather than
requests from the intake clerk. The alternative — one agent seat doing intake,
matching and payment preparation until agent-to-agent work exists — was rejected
for losing the separation between the agent that matches and the one that
prepares payments.

An event is data, never an instruction: like a request (§5), it carries no
authority.

### Safeguards, built in from the start

1. **The record is the truth; events are wake-up calls.** The invoice's own
   status says there is work. An event wakes the agent promptly; the agent also
   **sweeps** its pile on a timer. The bus publishes directly with an accepted
   crash window (`AUTHORIZATION.md` §7) — fine for the audit trail, not for a
   work trigger — and the sweep turns a lost event into a delay instead of a lost
   invoice.
2. **Claim before acting.** Events can be delivered twice, and two replicas can
   race. An agent claims work with a conditional state change ("unmatched →
   matching, only if still unmatched") and proceeds only if the claim succeeded.
   Every agent action is safe to repeat.
3. **Stuck states have deadlines.** A case in a state longer than its deadline
   ("filed but unmatched for 2 days") raises an inbox item — a small, early slice
   of the watch-and-alert pattern, enough that stalled work complains.
4. **The event carries the id; the agent reads the record.** An agent never works
   from an event's body. It reads the current record through its own capability,
   authorized as its seat at the moment it acts. The contract between seats stays
   "event key plus an id", and a change to what a capability returns cannot
   silently change another agent's input.

Smaller: a seat ignores events caused by its own actions, and per-seat budgets
(§4) bound any cascade that slips through. Each agent is tested against its
trigger events.

### The case journal

Whenever a capability acts on a case, `@requires` appends a **journal entry in the
same transaction as the action**: the case, the seat, the holder, the capability,
the outcome, and the approval message if there was one. If the action committed,
its entry exists; if it rolled back, neither does. Events are still published
after commit to wake agents, but nothing a user sees depends on them arriving —
the reliability half of an outbox without its delivery machinery. The journal is
also what a sweep catches up from, and what scoring will later read (§7).

### Subscriptions are declared by the manager

Which events an agent seat works on is part of the organization's design, set by
the person who answers for the seat — "AP Matching works on newly filed
invoices" — visible on the seat page and recorded, like delegations and limits.
Agents do not subscribe themselves. This is the subscription surface
`AUTHORIZATION.md` §10 lists as unbuilt; delivery stays authorized per
subscription, at every delivery, as the bus already does.

### Seeing the work as a workflow

Two views, both **derived from the system rather than drawn**:

- **The process map** — how work is designed to flow — generated from the
  declared subscriptions and the events each capability emits:

  ```
  AP Intake ──invoice.ingest.succeeded──▶ AP Matching ──invoice.match.succeeded──▶ AP Payment Prep ──▶ AP Accountant (release)
                                               │
                                               └── beyond tolerance ──▶ AP Accountant (inbox)
  ```

  Nobody draws it, so it cannot drift from what runs — the reasoning behind
  generating `registry.json` from the code.
- **The case view** — what happened to *this* invoice — the map with one case's
  journal laid over it: steps done, by whom and when; where it is now and for how
  long; what waits in whose inbox, and until when; what is past its deadline; what
  was refused or failed. Each step opens its journal entry, approval and the
  person's own words included.

The same data gives managers a **bottleneck view**: how many cases sit at each
step now. Both views are authorized like everything else — a person sees journal
entries only as far as their seat may — so a care home manager could follow their
own invoices without seeing the rest of AP.

**Built** (#33): all three are served as data at `/api/process/map`,
`/api/process/cases/{case}` and `/api/process/bottlenecks`, each covering the
caller's part of the chart; a case is shown only as far as its record would be,
through the project's `@case_record` loader (`EVENT-DRIVEN-WORK.md` §9). The
screens come with the frontend phase.

---
## 6. The inbox — management by exception 🟢

> The buildable design — tables, the risk gate's mechanics, raising and deciding
> items, the approval guards, deadlines, vacancies, budgets and facts — is
> `INBOX.md` (`CRADLE-DECISIONS.md` #31).

**Decided 2026-10-02.** The inbox is the main surface for the people who
supervise; chat is how a person works *with* their own agents. Twenty people
cannot watch the conversations of hundreds of seats, and need not. Limits (§4)
and the risk gate (§4) both send work up to the owner, so the inbox is part of
the first phase, not a later addition.

### What reaches it

In the first phase, two kinds of item: **escalations beyond a limit** (the
40,000 invoice) and **confirmations** of `irreversible` or `external` calls not
covered by a pre-authorization. Requests routed from other seats arrive with
agent-to-agent work (§5); alerts arrive with the judgment layer (§4).

Items are addressed to the **owner seat**, not to a person: whoever holds the seat
sees them, someone covering it sees them by acting in it (§2), and a vacant
seat's items go to the next occupied seat up.

### What an item shows

Built from the record, not from the agent's own account:

| An inbox item shows | |
|---|---|
| What arrived | The invoice, order, call or alert, as received |
| What the agent did | Every step so far, from the audit trail |
| What stopped it | Which limit, or which risk class |
| What it proposes | Its proposed action, exactly as it would execute, with reasons |
| Who answers for it | The seat whose decision this is, and the deadline |
| The actions | Approve, correct, reject with a reason, or take over |

Every outcome is an event and an audit record.

### Every item is a conversation

A person in doubt asks. Each item opens into a conversation with the agent that
raised it, already in the context of the case — "why do you think it's a
duplicate?", "show me what this supplier invoiced last quarter", "what if we pay
only the delivered part?" — for as long as they need. They may ask the agent to
revise its proposal, and it does. Talking to your own agents outside any item
stays as it is today.

**In that conversation the agent acts on its own seat's authority, not the
person's.** "Just pay it" does not let it pay: it turns the instruction into a
revised proposal for the person to approve. A request never carries authority
(§5), including a request from someone with more authority than the agent.

### Approving by message or by button

Both, at the person's choice — typing "ok, pay it" is as good as pressing
Approve, and on voice the spoken confirmation is the message. The developer's
point (2026-10-02): current models understand which version "go ahead" means;
ambiguity is not the risk. Three guards make message approval safe:

1. **Only the person's own message approves.** An approval is recognised only in
   a message the person sent through their authenticated session in that item's
   conversation — never in a document, email or call the agent read, nor in the
   model's own output. The model recognises that a message *means* approval; the
   system checks that the message *came from* the person.
2. **The approval binds to what the person last saw.** It executes the proposal
   version on screen when the message was sent. If the agent revised the
   proposal after it, the agent asks again. This closes the gap in which a
   manipulated agent changes an amount between "yes" and execution.
3. **The record keeps the person's words** — the exact message, the version it
   approved, and what executed.

A project may require the button for its own high-stakes actions (releasing
payroll, say); that is project policy extending the framework (`CRADLE-DECISIONS.md`
#15), not a Cradle default.

### Deadlines escalate

An item has a deadline, set by the owner per seat. An item not acted on by its
deadline **escalates one seat up the chart**, and the escalation is recorded in
its conversation. Stuck in an inbox is where AP work dies today.

*As built* (`INBOX.md` §6, §7): the item moves to the seat directly above even
when that seat is vacant, because whoever covers a vacant seat sees its items —
so nothing waits on an empty chair, and the move is never lost. At the top of
the chart the item is marked overdue, once.

### Corrections teach

When a person corrects or rejects an item, or explains something in its
conversation, the agent records *why* in its fabric — "the October price rise was
agreed" — so the same case is handled cleanly next time. This is cognitive
memory, within the rule in `AUTHORIZATION.md` §11.

*As built* (`CRADLE-DECISIONS.md` #96, #97; `AGENT-RUNTIME.md` → "What people
corrected"): when an approved version differs from the agent's first, the
correction is kept in `seat_corrections`. Every turn of the seat lists the five
newest it may still use, and the `teach_corrections` job writes each into the
seat's fabric as a `LESSON` concept after its approval commits. A capability whose
corrections are about the case, never a lesson, declares `learns=False`.

The share of work that needs a person, week by week, is the clearest measure of
value the organization can show itself or its clients.

---

## 7. Performance — authority follows the record 🟢

The developer asked for this as the conceptual frame; none of it is a feature
yet, and the mechanisms below are direction rather than design.

### Measure outcomes, verified against ground truth

A scorecard is built from outcomes the organization can check independently —
the bank statement, the delivered order, the customer's reply, the auditor's
finding — **never from the agent's own account** of how it did. The audit trail
and the case trace (§5) are what make this possible: every action and its result
is already recorded.

| Dimension | What is measured | Checked against |
|---|---|---|
| Throughput | Cases closed end to end without a person | Cases opened and closed |
| Accuracy | Results that turned out to be right | Bank, delivery, customer, audit outcomes |
| Exception quality | Escalations that were needed and well prepared | How the person resolved them |
| Speed | Time to done, or to a decision | Timestamps |
| Cost | Spend per unit of work | Usage against the seat's budget |
| Conduct | Attempts outside its authority | Refusals and confirmations in the record |
| Satisfaction | Ratings from people and customers | Feedback tied to the case |

### Rewards and penalties are changes to authority

An agent has no salary. Its equivalents define its job, and they change through
the same governed path as any other change of authority — **never by an agent
acting on its own record**:

| Rewards | Penalties |
|---|---|
| More autonomy: higher limits before a person confirms | Less autonomy: more actions need confirmation |
| Wider scope: more capabilities delegated | Narrower scope: capabilities withdrawn |
| More work routed to it; a larger budget | Less work; a smaller budget; a lower rate limit |
| Promotion to a seat with more responsibility | Retraining: corrections reviewed into its memory |
| Becoming the template for new seats of its kind | Suspension, or retirement of the seat |

Every new agent starts on **probation**: narrow scope, low limits, many
confirmations. A whole class of agents can be suspended at once if something goes
wrong. And a manager's own performance includes their agents' — supervising a
team of agents is accountable work.

Mechanically, every row of that table is a change §3 and §4 already describe —
delegation, argument conditions, pre-authorization, routing preference, budget.
**Performance needs no new authority mechanism**, only something that proposes
changes to the existing ones. That is the reason to settle §4's limits question
first.

### Record now, score later 🟢

**Decided 2026-10-02.** The first phase builds the **record**, not the
scorecard: every case traceable from arrival to outcome, with ground truth — the
bank statement confirming a payment, a person's correction of an inbox item —
linked back to the case. Most of that already follows from the audit trail, the
case on every inbox item and recorded corrections; the one addition is a way to
attach "later turned out right or wrong" to a case.

Scorecards, trust levels, rewards and penalties come in a later phase, once
PrimeCare AP has a few months of history to calibrate against, so the questions
below are answered with numbers rather than guessed thresholds. Meanwhile the
dials performance will turn — limits, pre-authorizations, budgets — exist from
the first phase, and a manager turns them by hand on their own judgment, as with
a new employee.

### Open problems — for the scoring phase 🔴

- How long a record is needed before authority changes.
- How much of a reward or penalty is automatic and how much a manager decides.
  (The developer's preference for governable over automatic suggests: the system
  proposes, a person approves — as with learned routes.)
- Comparing agents doing different work fairly.
- Stopping a scorecard being gamed — by agents, or by the people setting their
  targets.

---

## 8. Worked example — PrimeCare accounts payable

PrimeCare, an adult-care provider, is automating invoice management. AP suits a
first deployment unusually well: the rules are written down, the truth can be
checked against the bank, the work is repetitive and measurable, and the risky
steps are few and clearly marked.

### The chart

```
Finance Manager                         (human)
└── AP Accountant                       (human — accountable for AP)
    ├── AP Intake                       (agent)
    ├── AP Matching                     (agent)
    ├── AP Chasing                      (agent)
    └── AP Payment Preparation          (agent)
```

The AP Accountant position holds its authority through groups, say `ap_staff`.
The four agent seats were created by the AP Accountant and hold delegations from
it. Capability keys are illustrative — they are PrimeCare's to define.

| Seat | Pattern | Delegated | A person decides |
|---|---|---|---|
| AP Intake | Intake and triage | `invoice:ingest`, `invoice:read`, `supplier:read` | Unreadable or suspicious invoices; suspected duplicates |
| AP Matching | Match and reconcile | `invoice:read`, `purchase_order:read`, `delivery:read`, `invoice:match` | Differences outside tolerance |
| AP Chasing | Chase and coordinate | `invoice:read`, `supplier_message:send` (`external`, **pre-authorized**: suppliers on record, 20 a day) | Still stalled after its attempts |
| AP Payment Preparation | Prepare, never release | `payment_run:prepare` (condition: total ≤ 25,000) | Always — `payment_run:release` is `irreversible` and is not delegated |

### One invoice, end to end

1. An invoice arrives by email. **AP Intake** reads it, checks it, files it with
   `invoice:ingest` and opens a case; the journal records the step. A duplicate
   check is a business rule in the service, not a judgment.
2. **AP Matching** is subscribed to `invoice.ingest.succeeded`. The event wakes
   it with the invoice's id; it claims the invoice ("unmatched → matching") and
   reads it through its own capability. It finds no purchase order. Raising one is
   not its capability, and in the first phase it cannot ask another seat, so the
   case goes **up** to the AP Accountant's inbox: "no PO for invoice 4471 — chase
   the care home?"
3. The AP Accountant answers in the item's conversation — "yes, chase them" — and
   the case moves to "awaiting PO", the state **AP Chasing** works on. It emails
   the supplier and the requesting care home — external, but pre-authorized
   within its conditions. Three days later the PO number arrives; the invoice
   returns to "filed, unmatched", and AP Matching's next wake-up or sweep picks it
   up again. (With agent-to-agent work in a later phase, step 2 becomes a request
   straight to AP Chasing along a declared route.)4. Matching now finds a 4% price difference against a 2% tolerance. That is a
   business tolerance, so the item goes **up** to the AP Accountant's inbox with
   the invoice, the PO, the difference and a recommendation. The accountant approves it and
   notes why — "agreed price rise from October" — and AP Matching remembers it.
5. **AP Payment Preparation** adds the invoice to Friday's run. The run is under
   its 25,000 condition, so preparing it is within the seat. Releasing it is
   `irreversible`: it appears in the AP Accountant's inbox, and they release it,
   as themselves.
6. The AP Accountant goes on leave and the Finance Manager covers. The four agent
   seats keep working — their authority comes from the *position* — and their
   escalations reach the Finance Manager as the next occupied seat up.

Every step above is a journal entry, an event and an audit record, and the case
view shows them on the process map. When scoring arrives (§7), AP Matching's
scorecard is computed from what the bank statement later confirms, not from what
AP Matching reported.

### Before and after

Take a baseline before the agents start: invoices per week, the share needing a
person, days to pay, errors found later. Run the seats on probation with
everything irreversible confirmed, and watch the share needing a person fall week
by week. That number is the case for the next process and the next client.

---

## 9. What this adds to the framework

What each piece needs, against what exists today. Everything in the right-hand
column is unbuilt unless it says otherwise.

| Exists today (`AUTHORIZATION.md`) | Needed for this model |
|---|---|
| `Principal(kind="human"\|"agent", owner_id)` | `kind="position"`; `seat_id` on the caller; `positions`, `position_holders` — **built 2026-10-03** |
| Groups bound to principals | Groups bound to positions; appointing a holder to a seat — **built 2026-10-03** |
| Buddy rule designed (`#13`), not built | Delegation storage and live resolution against the parent seat — **built 2026-10-03** |
| Row predicates over data | Declarative (CEL-like) conditions on a delegation, with a transactional ledger (§4) |
| Risk classes declared and floored | Gate enforcement for agents — confirm-by-default and pre-authorization (§4) |
| Reach rule for administrators | Reach rule for creating, delegating to and moving seats |
| Event bus, delivery-time checks, audit | Declared subscriptions per seat; the case journal; claims, sweeps and stuck-state deadlines (§5a) |
| — | The inbox: items, conversations, approval by message or button, deadline escalation (§6) |
| — | Per-seat budgets and the ledger shared with limits (§4) |
| — | The process map and case view (§5a) |
| Admin pages over groups and principals | The chart, the seat page |
| — | Later phases: work items, routes and the seat directory (§5); the judgment layer and CEP (§4); scorecards (§7) |

**Suggested order** for the first phase's plan: positions as principals and
seats; agent principals with delegation, limits and the tool adapter; the inbox
with the risk-class gate and budgets; declared subscriptions with the case
journal; the process map and case view. Each step is useful alone — positions
alone already give "authority survives staff changes" to human-only projects.

---

## 10. Resolved, and what is still open

**Decided by the developer (2026-10-01/02):**

- A position is a principal (a third `kind`); groups bind to positions; a
  position never calls anything — a human or agent acts in it (§2).
- A caller acts in one named seat at a time, never the union of its seats;
  the seat switcher is hidden for anyone holding one seat (§2).
- Every agent is owned by a seat, never by a person; a deployment without an
  org chart gets one implicit seat per user (§2).
- Human seats get authority from groups, checked against the granter's reach
  at grant time; agent seats from live delegation by the seat above (§3).
  Uniform live delegation (silent cascades through people) and uniform groups
  (agents keeping authority their creator lost) were both rejected.
- No agent-to-agent communication in the first phase; routing between seats,
  the seat directory, declared routes and work items between seats are a later
  phase. An agent's only way out of its seat is up, to its owner (§5).
- Authority limits are declarative conditions (CEL-like) on a delegation,
  checked at the gate, with running totals from a transactional ledger; an LLM may
  draft a condition for the owner to approve but generated code never runs in the
  gate. Business rules stay in the service (§4).
- The judgment layer — rules, statistics, CEP, reasoning over memory — can only
  escalate, never permit; CEP feeds it, never the gate (§4).
- An agent calling an `irreversible` or `external` capability goes to its owner's
  inbox for confirmation by default; the owner may pre-authorize a specific
  `external` capability for a seat under conditions; `irreversible` is never
  pre-authorizable in Cradle's default (§4). Supersedes the hard deny in
  `AUTHORIZATION.md` §5.
- The inbox is the main supervision surface and part of the first phase:
  escalations beyond limits and confirmations, addressed to the owner seat;
  every item is a conversation with the agent, which keeps its own seat's
  authority; approval by message or button, recognised only in the person's own
  authenticated message and bound to the version they saw; unanswered items
  escalate up the chart after an owner-set deadline (§6).
- Agents cannot create agents; only people create seats (§3).
- The seat points at its HippoDb fabric; a new agent or a new holder inherits it
  whole, conversations included (§3).
- Per-seat budgets set by the owner, with warning and stop thresholds and spend
  rolled up the chart for reporting; budgets flowing down the chart are deferred
  (§4).
- Agent seats under a vacant position keep working; their items go to the next
  occupied seat up until the vacancy is filled (§3).
- Performance: record now, score later. The first phase links outcomes to cases;
  scorecards, trust levels and rewards and penalties follow once there is history
  to calibrate against (§7).
- Outbound contact law — AI disclosure, consent, opt-out, calling hours — is out of
  Cradle scope entirely; each project handles it (decided 2026-10-02).
- In the first phase work moves between seats through business events, not
  requests: events wake, records decide — sweeps, claims, stuck-state deadlines,
  agents reading the record by id. A transactional case journal is the source of
  truth for execution; subscriptions are declared by the manager; a process map is
  generated from them and a case view overlays the journal on it (§5a).

- Every agent is a Buddy; there are no separate agent kinds inside the framework.
- The org chart is modelled one to one; positions are held by a human or an
  agent, and authority belongs to the position.
- Owners delegate from their own authority and keep what they delegate;
  `effective(buddy) = effective(owner) ∩ delegated` (`CRADLE-DECISIONS.md` #13).
- Authority flows down and only shrinks, at every depth; accountability flows up.
- Agents created by managers or their recruits are official seats, visible to
  the manager and reassignable; reassignment re-checks authority. No private
  agents.
- Agents communicate freely, but a request never carries authority.
- Needing help is decided mostly deterministically: own seat; beyond limits → up
  to the owner, never sideways; not my capability or declared handoff → another
  seat, by capability, via the seat directory.
- Declared routes first; learned routing only suggests.
- Agent performance is scored from outcomes verified against ground truth;
  rewards and penalties are changes to authority; new agents start on probation;
  managers answer for their agents' performance.
- Tools: SDK memory tools and `discover_more_tools` only; every other tool is the
  project's, and an agent's tools follow its delegated capabilities.

**Proposed here, waiting for agreement:**

- One inbox item announcing a vacancy to the seat that starts receiving its
  agents' items (§3).
- For the later agent-to-agent phase: requests as work items on the event bus,
  with case trace, hop limit, loop detection and a per-case budget (§5).

**Open:**

- Which CEP engine the judgment layer uses, and the judgment layer's design as
  a whole (§4).
- Whether a route needs the receiving manager's acceptance (§5) — recommended:
  yes, once per route.
- The four performance questions in §7 — answered in the scoring phase, from data.

