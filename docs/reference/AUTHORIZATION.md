# AUTHORIZATION.md — Cradle's authorization framework

> **Reading this file.** It is long (~80 KB): read the section you need, found by its
> heading (`## 6a.`), not the whole file. Writing code against it day to day:
> `backend/CLAUDE.md` → "Authorization" is the short form.
>
> | To work on | Read |
> |---|---|
> | Why the service layer is the one gate; how services are organised | §1 |
> | Principals — people, positions, agent seats, the Buddy system | §2 |
> | The tables; tenants and invitations; column and row restrictions | §3 |
> | `@requires` and the capability registry | §4 |
> | Risk classes and hard gates | §5 |
> | Routes and `get_principal`; the admin endpoints; admin reach; the first administrator | §6a |
> | Events — checked at delivery, the audit log, transactions, Redis | §7 |
> | `make audit` Task 9 | §8 |
> | What was rejected · what is open · what is out of scope | §9 · §10 · §11 |

> **Status: built for human principals** (branch `auth_framework`, 2026-09-29).
> Designed across the 2026-09-27/28 sessions and revised while building —
> `docs/decisions/CRADLE-DECISIONS.md` #4–#8 record each revision and what it replaced.
> Sections are marked 🟢 built · 🟡 designed, partly built. What this phase
> deliberately leaves out — agent principals and everything that needs them — is
> listed in §10. The rationale sections are kept: they are what will be
> questioned later.

**What ships, in one paragraph.** Every service function and tool is a
*capability*: `@requires("<resource>:<action>")`, principal first, registered
from the code into the database (§4). A principal holds the union of its groups'
capabilities, with column and row restrictions composed least-restrictively
across groups and tightened per principal (§3). HTTP requests become principals
in one place, `get_principal` (§6a), and permissions come from a per-process
cache invalidated by database triggers (§2). Every call — success, failure,
denial — publishes an event carrying the caller's projected result; each
subscriber receives it only as its own current permissions allow, and the audit
log is one subscriber (§7). Administrators manage all of it over HTTP but never
beyond their own reach (§6a), the first one appointed by `make authz-grant`.
`make audit` Task 9 keeps the conventions it rests on from eroding (§8).

## Scope

**Authorization only.** Authentication already exists and is not in question —
JWT + bcrypt, `_require_user` in `agent/routes/auth_routes.py`. This document is
about what a caller is *permitted to do* once we know who they are.

It covers four levels the framework must express:

1. May this principal call this API / invoke this tool?
2. May it touch this entity at all?
3. May it see every **column** — John sees employee records but not `salary`?
4. May it see every **row** — John sees employee records but not a specific person's?

---

## 1. The service layer is the single enforcement point 🟢

Both HTTP routes and agent tools are thin adapters over the same functions in
`agent/services/<domain>/`. Authorization is enforced there, once, and
every caller inherits it — web, mobile, external parties, and agents alike.

```
      routes/           toolkits/            (future adapters)
   HTTP adapter        tool adapter          mobile · external
         \                  |                      /
          \                 |                     /
           ──────────  services/  ──────────────
                    (authorization here)
                           |
                         db.py
```

**This is already Cradle's documented architecture**, it has simply never been
built. `backend/CLAUDE.md:89-93` says to extract a service *"once a second caller
(a route AND a tool) needs the same logic"*, and that a service function *"takes
plain values in, returns plain values out — no `Request`, no `HTTPException`."*
`services/` and `toolkits/` are in the prescribed folder structure; neither
exists, and `TOOLS` ships empty. This work completes that design rather than
competing with it.

**Superseded:** an earlier version of this design put enforcement in the
database, on the reasoning that in-built agents reach the DB directly and so
would bypass any API-layer check. Routing agents through the service layer
removes that premise and is better — it keeps policy in Python, where the
decisions are expressive and unit-testable without HTTP or an LLM.

### How services are organised 🟢

**Not one file per domain.** `services/<domain>_service.py` is what
`backend/CLAUDE.md` used to prescribe, and it is wrong at any real size — it
becomes exactly the dumping ground the layering was meant to prevent. A domain is
a *package*, and modules inside it split by responsibility:

```
services/
  employee/
    __init__.py       ← the domain's public surface
    queries.py        ← reads
    commands.py       ← writes
    projections.py    ← column shaping (level 3)
```

Split further as the size thresholds already in `backend/CLAUDE.md` bite
(reconsider at 200 lines, split before commit at 350). Start with the obvious
split and extract under pressure, not preemptively — the same anti-premature-
abstraction rule that governs the rest of the repo.

This is orthogonal to authorization: the decorator and the principal parameter
are per *function*, and the audit checks walk the `services/` tree rather than a
named file. `backend/CLAUDE.md`'s folder-structure section describes this layout.

### What this does not give us, and the compensating control 🟢

A service layer is a *convention*; the database does not enforce it. Nothing
stops a tool, a script, or a future contributor from importing `db` and writing
raw SQL. That gap is closed by **`make audit` rather than by PostgreSQL** —
decided 2026-09-28, "audit rule first, RLS later". See §8.

PostgreSQL Row-Level Security and column `GRANT`s remain a deliberate *later*
option: defence in depth for when the agent surface outgrows what code review
covers. They are not the primary mechanism, and nothing in this design depends
on them.

---

## 2. Principals 🟢

Humans and agents are the same kind of thing — a principal with entitlements.
Cradle is moving from single-agent to multi-agent, and an agent is a system user
with its own identity.

```python
Principal(id, kind: "human" | "agent", owner_id: str | None)
```

`owner_id` is set for agents and null for humans. That single column is what
makes a Buddy expressible while letting everything else treat both identically.

A **position** on the organization chart is a principal too, in the database
(`principals.kind = 'position'`, migration 0001, `CRADLE-DECISIONS.md` #18): groups
bind to positions, so authority stays with the seat when its holder changes. A
position never calls anything, so no `Principal` object is ever a position — the
caller is a human or an agent acting *in* a seat, `seat_id` naming it
(`agent/authz/principal.py`).

### The Buddy system 🟢

**Built 2026-10-03** as agent seats — see `VIRTUAL-EMPLOYEES.md` §4 "As built".
The owner is now a seat rather than a person (`CRADLE-DECISIONS.md` #19), and a person
holding no seat owns their Buddy through an implicit seat carrying their own
groups, which is the rule below unchanged.

Every user has their own agent — their Buddy. **A Buddy is a virtual employee**
(revised 2026-10-01, `CRADLE-DECISIONS.md` #13): its owner gives it capabilities from
their own, on the owner's My access page, and keeps them. A Buddy's entitlements
are its owner's, narrowed to what was delegated:

```
effective(buddy) = effective(owner) ∩ delegated(owner → buddy)
                   resolved on demand, invalidated on change
```

This replaces "a Buddy is exactly equal to its owner". That rule existed because
an earlier "the owner picks 75 of their 100" model was thought unworkable: grants
come from groups, and groups are bundles you cannot take a subset of. Delegation
taken over **capabilities** rather than groups does not have that problem — the
owner's capabilities are already enumerable, one key each. It is not a grant
either: like a principal restriction it can only narrow, so groups stay the one
place access is widened. The owner's column and row restrictions carry over
through the intersection, and an owner losing a capability takes it from the
Buddy at the same moment.

A Buddy's tools follow the same delegation: a tool backed by a capability is the
Buddy's when that capability is, and the memory tools are every agent's. Tools
are agent scope — the admin panel lists them (`GET /api/admin/tools`) and does
not grant them to humans. Built 2026-10-03: `AgentAdapter` offers an agent exactly the
tools its delegated capabilities back (`agent/toolkits/adapter.py`), and the reference
runtime runs every tool call through it (`AGENT-RUNTIME.md`).

Resolving on demand rather than snapshotting means revocation propagates
immediately — there is no stale copy anyone has to remember to refresh.

**Resolved on demand, invalidated on change** 🟢 (revised 2026-09-29,
`CRADLE-DECISIONS.md` #5). The original rule was "resolved per call, never cached",
which made revocation immediate by never keeping anything. At event frequency
that cost about three queries per delivery per subscription, so each process now
keeps resolved `Permissions` in memory (`agent/authz/cache.py`) and the database
invalidates them:

- **Triggers** on `principal_groups`, `group_functions`, `data_restrictions` and
  `system_functions` call `pg_notify('cradle_authz', …)` on every change —
  `principal:<id>` when one principal is affected, `*` when a group or
  capability is. Every writer invalidates, hand-typed SQL included; group
  deletion reaches members through the cascade's own row triggers.
- `pg_notify` is **delivered only on commit** and dropped on rollback, so the
  cache is never cleared for a change that did not happen, nor before the change
  is visible to the lookup that refills it.
- **A listener in every process** (`agent/authz/listener.py`) holds one
  dedicated connection running `LISTEN cradle_authz` and evicts on each message.
  Every uvicorn worker and every replica runs its own, so one commit evicts
  everywhere.
- **The cache is only trusted while invalidation is live.** It starts disabled,
  is enabled once `LISTEN` succeeds, and is cleared and disabled the moment the
  connection fails — a message sent while nobody listened is gone. Disabled, every
  lookup reads the database: slower, never wrong. A quiet connection is probed
  every few seconds, because a dropped one otherwise looks like a quiet period.
- **A lookup racing an invalidation is returned but not kept**, detected by a
  generation counter, so the result read just before a revocation committed is
  never cached.

A revocation therefore takes effect within a notification's latency of its
commit. The costs: one extra connection per process, and `LISTEN` cannot pass
through PgBouncer in transaction-pooling mode — such a deployment connects the
listener to PostgreSQL directly, or sets `AUTHZ_CACHE_SIZE=0` to resolve every
call from the database as before.

**The consequence to be deliberate about:** because a Buddy has its owner's full
reach, and unlike its owner can be talked into things by a document it read, the
entitlement system alone no longer contains a compromised agent. Risk classes
(§5) are what replace attenuation as containment.

### Constructing an agent principal 🟢

An HTTP adapter reads the principal from the `Authorization` header. A tool
adapter has no header: it builds the principal from the Buddy's own identity plus
its owner, resolved at invocation time, and **never from anything the model
emitted**. This is the boundary to guard hardest — it is the only place where
untrusted text sits near identity.

**An agent acting for a person** (`CRADLE-DECISIONS.md` #104) — the Screen Assistant
answering someone in the Assistant panel — is built with `Principal.for_person(person)`:
its permissions become `permissions.intersect(agent, person)` — the capabilities both
hold, every column either may not see hidden, only rows both may see (their row filters
AND-ed), both sides' conditions; budgets stay the agent's — and `on_behalf_of` names the
person, which the audit keeps. A seat whose permissions say `on_behalf_only` (the Screen
Assistant's) is refused at the gate for any call made for nobody.

**A person's buddy** (`CRADLE-DECISIONS.md` #114) is built the same way, from the other
side. `decisions.py` resolves a seat of kind `buddy` to every live capability less those
withheld from it — by its person, or for a group of theirs or of a seat they hold
(`buddy_withheld`) — with `on_behalf_only`, so alone it may do nothing.
`buddies.for_person(agent, person)` intersects that with the person *in the seat they act
in now*, which makes the buddy's rights that seat's — capabilities, hidden columns, rows,
conditions — less what is withheld, and adds back `AGENT_INBOX`, the way up to its owner.
Its budgets stay its own. A trigger tells the cache when a person's groups, holdings or
withholdings change, so the next call sees it.

### Agents outside the Buddy system 🟢

Background reconciliation agents, data-science agents and similar sit outside
this framework deliberately. They are what Cradle is *today*: a single agent with
direct database access, and its own fabric, entirely separate from any Buddy's.

**Their authorization boundary is access to the agent itself, not what the agent
can do.** Invoking one is a system function like any other —
`analytics_agent:query` — granted through the same `groups` mechanism to a small
population (data scientists, executives). Once a human is through that gate the
agent's reach is its own, and the control is an audit trail rather than a
narrower entitlement set. This is power delegated with accountability attached:
the human who invoked it answers for what it did.

Two things follow, and both are load-bearing rather than incidental.

**The audit trail has to make accountability real.** It needs who invoked, what
they asked, which queries and tools ran, and what came back — at least in
summary. An entry reading "the CEO used the analytics agent at 10:03" is a log,
not an accountability record, and accountability is the entire control here.

**These agents are the trigger condition for the RLS deferred in §1.** The
moment a principal reaches the database without passing through the service
layer, the service layer stops being a complete enforcement point. That is when
row-level security earns its complexity — not before.

One residual worth knowing rather than designing around: a privileged agent that
reads untrusted content can be steered by it, and the accountable human may not
know it happened. The containment for that is not more authorization — it is
keeping these agents read-mostly, with anything irreversible or externally
visible still subject to the §5 hard gates whoever invoked it.

---

## 3. Data model 🟢

```sql
system_functions  (id, key, kind, module, function, risk_class, description, retired_at)
system_events     (id, key, source_function_id, description, retired_at)
groups            (id, name, description, tenant_id)
group_functions   (group_id, function_id)
principals        (id, kind, owner_id, tenant_id)       -- kind: human | agent | position
delegations       (seat_id, function_id, granted_by, revoked_at)  -- agent seats; VIRTUAL-EMPLOYEES §4
principal_groups  (principal_id, group_id)
data_restrictions (id, scope, target_id, resource, denied_columns, row_predicate, tenant_id)
```

- **`system_functions.key`** is the stable identity — `employee:read`, not the
  Python function name. See §4 for why this matters more than it looks.
- **`system_functions.kind`** is `service` or `tool`. Not every capability is a
  service function — see "Capabilities, not only service functions" in §4.
- **`system_events`** is the catalog of every event the system can emit, mostly
  derived from the capabilities that emit them. See §7.
- **`groups`** hold the allowed set of functions, and are the *only* grant path
  🟢 — no principal holds functions directly. A principal may belong to many
  groups and holds the union of their functions.
- **`data_restrictions.scope`** is `group` or `principal`, covering levels 3 and 4
  at both granularities.
- **A position is a principal** (added 2026-10-03, migration 0001), so groups and
  principal-scope restrictions bind to a seat on the organization chart through
  the same two tables. Its title, reporting line and dated holders live in
  `positions` and `position_holders` — see `VIRTUAL-EMPLOYEES.md` §2. A position
  never calls anything; no `Principal` object is ever one. A human position opened
  beneath another starts with a copy of its parent's principal-scope restrictions
  (`CRADLE-DECISIONS.md` #82).
- **`tenant_id`** is nullable, so single-tenant applications ignore it 🟢 — but
  `Principal` always carries the field, so a decision cannot silently forget the
  dimension. The `groups` uniqueness constraint is `UNIQUE NULLS NOT DISTINCT`
  for the same reason: PostgreSQL treats NULLs as distinct by default, so a
  single-tenant deployment could otherwise create two groups of the same name and
  silently split its own grants between them.

### How `principals` relates to `users` 🟢

`principals` is the identity an authorization decision is made *about*; `users`
is unchanged and holds the credentials of a human principal. They share an id
rather than being joined by a foreign key — adding one would mean altering
`users`, and `CREATE TABLE IF NOT EXISTS` skips a table that already exists, so
a deployment already running would never get it.

Instead `ensure_principal` runs at registration and again at login, so existing
deployments acquire their principal rows as users sign in. No backfill, no
migration. It deliberately does not *update* an existing row: a principal's kind,
owner and tenant are decided when it is created, and rewriting them on every
login would let an authentication path change an authorization fact.

### Putting people in a tenant 🟢

Added 2026-10-08 (`CRADLE-DECISIONS.md` #52, #53): until then every query matched tenants by
equality, but nothing ever gave a principal a tenant, so a multi-tenant project
could not be built from Cradle's surfaces.

- **`tenants`** names each tenant (migration `0013_tenants.sql`). The other
  `tenant_id` columns carry no foreign key to it, so deployments with older ids
  still start.
- **The operator places each tenant's first administrator**:
  `make authz-grant EMAIL=… TENANT="Garage A"` creates the tenant if missing,
  places the user in it, and creates the administrator group there.
- **That administrator invites the rest, by email** — `authz_invitation:create`,
  `:list`, `:revoke` (`/api/admin/invitations`); one open invitation per email
  and tenant.
- **The application verifies the email; Cradle only asks.** Cradle sends no mail
  and does not know how a project proves an address belongs to someone — an
  emailed link, a code, single sign-on, an administrator who knows them. The
  project installs a verifier at import,
  `tenancy.install_email_verifier(lambda user_id, email: …)`, answering `True`
  once it has verified that the person signed in controls the address. A
  tenant-less person whose email is verified and invited joins the inviting
  tenant at registration, at sign-in, or at once through `POST /api/me/invitation`
  (for the application to call when its verification completes). The oldest open
  invitation wins. The new member holds nothing until granted.
- **No verifier, nobody joins.** Joining on an unverified address would let
  whoever registered it first into the inviting tenant. A project whose AGENT.md
  §10 says `**Tenancy:** multi` must install one — `make audit` Task 11 fails it
  otherwise; a single-tenant project needs none.
- **Without an invitation a person joins no tenant** and holds nothing; in a
  multi-tenant deployment the tenant-less side is the operator's own.
- **A tenant is set once** (`agent/authz/tenancy.py:place`): only an empty
  tenant is filled, and only for a principal holding no group, seat or agent,
  since those belong to the tenant they were made in. Sign-in never *changes* a
  tenant; it only fills an empty one for a verified invitee. Moving someone
  between tenants is not supported — they register again with another email.
- A single-tenant application ignores all of this: no tenants, every
  `tenant_id` null, registration open as before.

**Support across tenants is project scope** (2026-10-08). A principal is in one
tenant and every check is equality, deliberately: there is no cross-tenant
principal and no read-everything operator. A vendor's support staff who must see
a client's data get an account **in that tenant**, invited by its administrator
and granted a read-only group there — audited like anyone's access, and
removable by the client. One account per tenant they support. A project needing
more records it as a 🔴 rather than bypassing the tenant checks.

**Idempotent DDL sufficed for this phase, and no longer suffices on its own.**
Everything this phase added was new, so `IF NOT EXISTS` created it correctly on
old and new databases alike. What that idiom cannot do is *evolve* a table, and
the first change to an existing table was named as the trigger for adopting a
migration mechanism. The virtual employee work pulled it (2026-10-03,
`CRADLE-DECISIONS.md` #26): the baseline `CREATE TABLE` statements stay frozen as they
first shipped, and every later change is a numbered SQL file in
`agent/migrations/`, applied once each at startup by `agent/migrate.py` — see
that folder's README for the rules.

### The JSON restrictions 🟢

`denied_columns` and `row_predicate` are `jsonb`, because the shapes genuinely
vary per resource and a migration per column would be miserable. Three guardrails
make that safe:

**Fail closed.** Validate the shape on write. Treat unparseable or unrecognised
restrictions as *deny*, never as "no restriction" — a typo must not silently
disable a control.

**Principal-level may only tighten, never loosen** 🟢 (decided 2026-09-28). A
genuine exception — "Jane is in analysts but needs salary access" — is handled
with a group, not a per-principal grant. So there is exactly one place access is
widened, and exactly one place it is narrowed.

**Within one group, every restriction on a resource applies** 🟢 (fixed
2026-09-29): denied columns union and row predicates are all required, as at
principal scope. Previously the last row read replaced the others, in an order
SQL does not guarantee.

**Across multiple groups, both grants and permissions union** 🟢. A principal
belongs to many groups and holds the union of their functions; if any group
permits `salary`, they see it. So adding a group never reduces what someone can
see — the behaviour an admin expects — and principal-level restrictions stay the
only mechanism that narrows access.

**Row predicates are structured, not SQL.** `{"field": "department", "op": "eq",
"value": "finance"}` with an enumerated operator set — deliberately less
expressive than a SQL fragment, and parameterisable rather than interpolated.

---

## 4. The function registry 🟢

Every service function is registered in the database. The mechanism mirrors
HippoDb seeding (`backend/scripts/seed_load.py`): a declarative source, an
idempotent reconciler, a pure comparison function that is trivially testable.

```
  @requires in services/ and toolkits/          ← truth
              │  make register-functions
              ▼
  backend/agent/authz/registry.json             ← committed, reviewable
              │  reconcile at backend startup
              ▼
  system_functions + system_events tables       ← derived state
```

```json
{
  "version": 1,
  "capabilities": [
    {
      "key": "employee:read",
      "kind": "service",
      "module": "agent.services.employee.queries",
      "function": "get_employee",
      "risk_class": "read",
      "description": "Read one employee record.",
      "entity": "employee_id",
      "entity_from_result": null,
      "audit_fields": ["department"]
    }
  ],
  "events": [
    {"key": "employee.read.failed", "source_key": "employee:read", "description": "…"},
    {"key": "employee.read.succeeded", "source_key": "employee:read", "description": "…"}
  ]
}
```

`description` is the docstring's first paragraph. `entity`, `entity_from_result`
and `audit_fields` (added 2026-10-01) are in the file but not in `system_functions`:
they shape runtime behaviour rather than the catalog, adding columns needed
the migration mechanism §3 then deferred, and what the audit log keeps is a privacy decision
that belongs in a review diff. The capability detail endpoint (§6a) reads them from
the file; a retired capability, no longer in it, reports them as unknown.

The file is `agent/authz/registry.json` rather than the `services/functions.json`
first designed, because it spans `toolkits/` as well as `services/`. Gate 9c
(§8) fails the build when it and the code disagree.

```python
def reconcile(desired: list[FunctionSpec], existing: list[FunctionRow]) -> Reconciliation:
    """to_insert / to_update / to_retire. Pure — no database access."""
```

### Capabilities, not only service functions 🟢

Every service function is a tool, but **not every tool is a service function**. A
PDF generator, an image interpreter, OS access — these are invocable capabilities
that touch no business entity, live in `toolkits/` rather than `services/`, and
still need authorizing, granting and auditing exactly like everything else.

So the registry is of **capabilities**, with service functions as one kind.
`system_functions.kind` is `service` or `tool`, `@requires` decorates both, and
`register_functions.py` walks `toolkits/` as well as `services/`. One registry,
one grant path through groups, one set of risk classes — rather than a second
parallel mechanism for the half of the surface that is not business logic.

Two consequences follow. **Levels 3 and 4 simply do not apply** to a capability
with no entity behind it: `data_restrictions` never references it and the model
degrades to levels 1 and 2, which needs no special case. And **this is where risk
classes earn their keep** — OS access handed to a Buddy means the Buddy can read
whatever the process can, which is the prompt-injection nightmare in a single
line. Capabilities of that sort should classify as `irreversible` or `external`
by default, and therefore be denied to agent principals until a human grants them
deliberately.

### Three things `seed_load.py` does not have to handle, and this does 🟢

**`seed_load` is insert-only.** Its core is `[c for c in desired if c.label not in
existing_labels]` — nothing is ever updated or deleted. This reconciler must do
all three, and delete is where the danger lives.

**Renames must not read as delete + insert.** If identity were the Python
function name, renaming `list_employees` to `list_staff` would drop the old row
and create a new one — and every group grant pointing at the old row would vanish
on the next startup. Keying on `employee:read` makes a rename an *update* to the
implementation path, and grants survive.

**Retire, never delete.** A function absent from code whose grants still exist
must not have those grants cascaded away automatically by a deploy — a partial
deploy or a rolled-back branch would look identical to a deliberate removal. Set
`retired_at`: calls denied immediately, grants preserved and visible as stale
configuration for someone to clean up on purpose.

Also: reconciliation runs on every boot, so two replicas starting together both
reconcile — it needs `ON CONFLICT` idempotency or an advisory lock. And a missing
or unparseable `registry.json` means **refuse to start**, not run against a
stale registry.

---

## 5. Risk classes and hard gates 🟡

Entitlements say what a principal *may* do. Risk class says what an **agent** may
never do, whatever its groups say — deny-wins, not overridable by configuration.
This is `AGENT.md §10`'s "hard gates", and with attenuation gone it is the only
containment for a prompt-injected Buddy.

```
read  <  write  <  irreversible  <  external
```

**A model-assigned label cannot be the foundation.** If a coding agent writes
`risk_class="read"` on a function that issues an `UPDATE`, containment silently
evaporates. Three mechanisms make the label trustworthy without trusting the
author:

1. **Unclassified defaults to most-restrictive.** Forgetting, or omitting, closes
   the function to agents. The failure surfaces as *"my Buddy says it can't do
   that"* in testing, rather than *"my Buddy wired the money"* in production.
2. **The audit verifies the label against the code.** A class may be *raised*
   freely but never lowered below what static analysis evidences — a function
   labelled `read` whose body reaches a write path or an outbound HTTP client is
   a build failure. The label becomes a checked claim, not a claim.
3. **The registry may raise a class, never lower it** 🟢 (resolved 2026-09-28).
   The code declares, static analysis enforces a floor the declaration cannot go
   below, and an admin can make a function *stricter* for agents through the
   registry — but nobody, in either place, can make it looser than the code
   evidences. That mirrors the tighten-only rule for data restrictions: one
   direction of travel, in both places, so there is never a question about which
   source wins.

**As built (2026-09-29):** the label — `@requires(..., risk=...)`, stored as
`system_functions.risk_class` — and mechanism 2, the build-time floor (§8, gate
9d). **Built 2026-10-04:** the enforcement itself — an agent's `irreversible` or
unclassified call goes to a person to confirm, and an `external` one too unless
its owner pre-authorized it (`INBOX.md` §3). **Not yet built:** mechanism 3, the
registry override. Administration stays restricted to humans outright (§6a).

**Built 2026-10-04** as below (`INBOX.md` §3, `CRADLE-DECISIONS.md` #22, #31): an agent
calling an `irreversible` or unclassified capability, or an `external` one not
pre-authorized, raises `ConfirmationRequired` in `@requires`, and the tool
adapter turns it into an inbox item holding the exact call. People are never
stopped by the risk gate. The registry override (mechanism 3) is still unbuilt.

**Revised in design, 2026-10-02** (`VIRTUAL-EMPLOYEES.md` §4): for agents the
gate is *confirm by default* rather than deny — an `irreversible` or `external`
call goes to the owner's inbox for a person to approve — and an owner may
pre-authorize a specific `external` capability for an agent seat under
conditions. `irreversible` is never pre-authorizable in Cradle's default.

**Capabilities that always ask** (2026-10-08, `CRADLE-DECISIONS.md` #54): an `external`
capability declared `@requires(..., risk="external", preauthorizable=False)` can
never be pre-authorized — sending statements to customers, say, where every
agent's call must wait for a person whatever a manager would like. The endpoint
refuses it, the setup assistant never offers it, the process map shows a person
confirming, and the gate ignores a pre-authorization recorded before the
declaration changed. The flag is in `registry.json` and the capability detail.

**Capabilities that work outside the system** (2026-10-09, `CRADLE-DECISIONS.md` #63):
an `external` capability, or one declared `outside=True` because it calls a model,
runs with no unit of work around it and is journalled after it returns. An agent's
limits and budgets are checked and counted first, in a short transaction that
commits before the call, and given back if the call raises — so no lock is held
while the outside service works. Such a function must not be `@transactional`
(`make audit` Task 9g). `outside` is in `registry.json` and the capability detail.

**Would this be allowed?** (2026-10-19, `CRADLE-DECISIONS.md` #94): a person who
manages an agent seat asks the gate what it would do with a call — `POST
/api/org/agents/{id}/dry-run` with a capability and its arguments
(`org_agent:dry_run`, risk `read`) — and gets `allowed`, `needs_approval` (with the
seat the item would show at), `refused` or `stopped`, and the reason: the risk, the
limit by its sentence, the budget, the compute cap, the event limit, the stop, or
not delegated. It is the gate's own answer: the gate is one set of checks,
`limits.assess` and `limits.reserve` run the same ones in the same order, and
`assess` counts, locks and writes nothing — the event limit is read, not counted.
People ask it; the agent has no such tool, so it cannot probe its limits silently
(it is told them every turn, #86).

**Pre-approval under a rule** (2026-10-19, `CRADLE-DECISIONS.md` #95): an `external`
capability pre-authorized for an agent seat may carry a condition — the agent acts
without asking only while it holds, and asks a person otherwise. It is checked after
the limits, so a rule never lifts one; `irreversible` is never pre-approved. Each call
it let through is recorded in `preapproved_calls` (`INBOX.md` §3).

---

## 6. Enforcement in code 🟢

```python
@requires("employee:read")
def list_employees(principal: Principal, *, department: str | None = None) -> list[Employee]:
    ...
```

**The principal is a required first parameter**, never an ambient `contextvar`.
Omitting authorization then fails as a `TypeError` at the call site rather than
silently passing — and "every service function takes a principal" is mechanically
checkable, which an ambient context is not.

---

## 6a. The HTTP adapter and administration 🟢

Numbered 6a rather than renumbering, since §7–§11 are cited by number elsewhere.

### Where a request becomes a principal

`get_principal` (`agent/routes/identity.py`) is the one place an HTTP request
becomes a `Principal`. The JWT says only *who* is calling. Everything else the
framework needs — kind, owner, **tenant**, permissions — comes from the database
through the per-process cache, never from the token: a token lives for
`JWT_TTL_HOURS`, and a tenant change or a revoked group must not (decided
2026-09-29). The principal row is cached beside its permissions and invalidated
by a trigger on `principals`, so the steady state costs no query.

**Seats** (added 2026-10-03, `VIRTUAL-EMPLOYEES.md` §2). A caller holding a
position acts *in* it: `Principal.seat_id` is set, `acts_for` is the seat, and
permissions are the seat's alone — the caller's own groups do not add to them.
The token may name the chosen seat (`POST /api/me/seat`), but holdership is read
through the cache on every request, so a token only selects among seats held
now. No seat held: today's behaviour. One: that one. Several: the one named, or
409 until one is chosen. In the frontend, `SeatGate` (`frontend/src/components/`)
offers the choice and `lib/seats.ts` re-issues the token (`frontend/CLAUDE.md`,
"Seats").

A route that needs the caller takes `principal: Principal = Depends(get_principal)`
and passes it to a service. The answers are kept distinct:

| Status | Meaning | Raised by |
|---|---|---|
| 401 | We do not know who you are — no token, a bad token, or a token naming a principal with no row (issued before the framework existed; signing in again creates it) | `get_principal` |
| 403 | We know, and the answer is no — `{"detail": "not permitted", "capability": ...}` | `NotPermitted` from `@requires`, mapped in `routes/errors.py` |
| 409 | `{"detail", "code": "seat_required"}` — you hold several seats and have not chosen one to act in (`GET /api/me/seats`, `POST /api/me/seat`); the `code` tells it apart from a domain conflict | `get_principal` |
| 403 | `{"detail", "capability", "limit"}` — an agent's call beyond its limits (`VIRTUAL-EMPLOYEES.md` §4) | `BeyondLimits` from `@requires`, mapped in `routes/errors.py` |
| 403 | `{"detail", "capability", "risk"}` — an agent's call a person must confirm (`INBOX.md` §3) | `ConfirmationRequired` from `@requires` |
| 403 | `{"detail", "capability", "budget"}` — an agent seat that has spent a budget (`INBOX.md` §8) | `BudgetExhausted` from `@requires` |
| 404 | Not found — including anything that exists outside your tenant, since saying "forbidden" would confirm it exists | `services.errors.NotFound` |

A 403 is also a failed capability call, so every refusal is in the audit log.

### The endpoints (per-user mode only)

| Endpoint | Capability | Returns |
|---|---|---|
| `GET /api/me/entitlements` | none — knowing what you may do needs no permission | your capabilities, denied columns and row filters, for a frontend to hide what you cannot do; `seat_id` and `acting_for` say on whose authority |
| `GET /api/admin/capabilities` | `authz_capability:list` | every capability, retired ones included (their grants still exist) |
| `GET /api/admin/capabilities/{key}` | `authz_capability:read` | one capability in full: its catalog row and retired date, its declaration (`entity`, `entity_from_result`, `audit_fields`; `null` once retired), its events, your tenant's groups granting it with their restrictions on its resource, and the other capabilities on that resource |
| `GET /api/process/map` | `org_process:read_map` | how work flows through your part of the chart: seats, event edges labelled with their filters, escalation, limit and confirmation edges (`EVENT-DRIVEN-WORK.md` §9) |
| `GET /api/process/cases/{case}` | `org_process:read_case` | one case's journal, refusals, inbox items and live claims — only if you may read its record: a `read`-class capability on its resource and, under a row filter, the project's `@case_record` loader admitting it; otherwise 404 |
| `GET /api/process/bottlenecks` | `org_process:read_bottlenecks` | cases waiting and stuck per pile, and open inbox items per seat, in your part of the chart |
| `GET /api/admin/events` | `authz_event:list` | every event type — what a subscription may name |
| `GET /api/admin/events/{key}` | `authz_event:read` | one event type: its source capability, what its body carries and the audit log keeps, your tenant's groups that may subscribe with what their restrictions strip, and its paired outcome. Subscriptions themselves live in code and are not listed |
| `GET /api/admin/tools` | `authz_tool:list` | the agent's tools, read from the code: the SDK's memory tools and `discover_more_tools`, and the project's own — each with the description and parameters the model sees, whether it is always-on, its capability if it has one, and the seed concepts that surface it |
| `GET /api/admin/groups` | `authz_group:list` | your tenant's groups with capabilities and member counts |
| `GET /api/admin/groups/{id}` | `authz_group:read` | one group's capabilities, members (with email) and restrictions |
| `GET /api/admin/principals?q=` | `authz_principal:list` | your tenant's principals with email and group names, optionally by case-insensitive email prefix; at most 50 — for picking members |
| `GET /api/admin/principals/{id}` | `authz_principal:read` | one principal's groups and principal-scope restrictions |

A human principal's email is its `users` row's (they share an id, §3); an agent
principal has none of its own and is shown with its owner's.

These are the template's own capabilities, in `agent/services/authz_admin/`,
registered in `registry.json` like any project's: the framework governs its own
administration rather than being a special case. The `authz_` prefix keeps them
clear of project domains — `group` and `event` are plausible business resources.

The write side — one capability per function, since a key names exactly one:

| Endpoint | Capability | Status codes |
|---|---|---|
| `POST /api/admin/groups` | `authz_group:create` | 201; 409 for a duplicate name in the tenant |
| `PATCH /api/admin/groups/{id}` | `authz_group:update` | 200; 409 |
| `DELETE /api/admin/groups/{id}` | `authz_group:delete` | 204 — grants, memberships and its restrictions go with it |
| `PUT` / `DELETE …/groups/{id}/capabilities/{key}` | `authz_grant:add` / `authz_grant:remove` | 204; 404 for an unknown capability |
| `PUT` / `DELETE …/groups/{id}/members/{principal_id}` | `authz_member:add` / `authz_member:remove` | 204 |
| `POST /api/admin/restrictions` | `authz_restriction:create` | 201; 422 with the reason for a restriction the engine could not apply |
| `DELETE /api/admin/restrictions/{id}` | `authz_restriction:delete` | 204 |
| `POST /api/admin/invitations` `{email, days}` | `authz_invitation:create` | 201; 409 if that email already has an open invitation; 403 for an administrator in no tenant |
| `GET /api/admin/invitations` | `authz_invitation:list` | your tenant's invitations, newest first |
| `DELETE /api/admin/invitations/{id}` | `authz_invitation:revoke` | 204; 404 once used or revoked |

`POST /api/me/invitation` needs no capability: a signed-in, tenant-less person
holding nothing, whose email the application's verifier accepts, joins the tenant
that invited them (200 with `tenant_id`; 409 otherwise). See "Putting people in a
tenant", §3.

### Administration without escalation 🟢

Letting administrators write means someone holding the grant capability could
otherwise build a group with every capability and join it. Three rules, enforced
in the services (`agent/services/authz_admin/`) so an agent tool calling the
same functions gets the same answers. A refusal is a 403 carrying the reason —
`{"detail": "cannot grant payroll:run: the group would be beyond your reach — it
grants capabilities you do not hold: payroll:run"}` — and, being a failed
capability call, an audit record with `failure="Refused"`.

**1. Within your reach** (`_reach.py`). Every change to a group asks: afterwards,
could the group give anyone — the administrator included — more than the
administrator has? A group is within reach when the administrator holds every
capability it grants **and**, for each resource it grants, it hides at least the
columns hidden from them and filters rows at least as strictly as they are
filtered. The restriction half is not optional: grants compose
least-restrictively, so an administrator with `salary` hidden who joined — or
granted into — an unrestricted group would lift their own restriction without
gaining a single capability. It applies to granting (to the group as it would
be afterwards), revoking, adding and removing members, deleting a group, and
lifting a group restriction. Retired capabilities cannot be granted at all.
Adding a member, and appointing a person to a seat, judge the group as that one
member receives it: narrowed by the member's — or the seat's — own
principal-scope restrictions, which apply on top of every group it holds
(`CRADLE-DECISIONS.md` #81). A manager filtered to one branch can then fill a seat
filtered the same way under an unfiltered group; a seat without the filter is
still refused.

Row strictness is judged **syntactically and conservatively**: the group's
predicates must contain the administrator's — every one they must satisfy, and
all of at least one of their alternatives. Deciding implication between
arbitrary predicates is theorem proving; a group that is as strict but written
differently is refused, which costs a rephrasing, never an escalation.

**2. Nobody lifts a restriction they are under.** Adding a restriction only
narrows access and needs just the capability. Deleting a *principal*
restriction requires the administrator to be unrestricted on that resource.

**3. Tenancy on every write.** Another tenant's group, principal or restriction
is not found — never forbidden, which would confirm it exists.

Two further rules, both stricter than the three agreed and added during
implementation:

- **Only humans administer.** An agent changing who may do what is the most
  valuable thing a prompt injection could achieve, and agent principals are out
  of scope for this phase. Revisit with the multi-agent work.
- **Restrictions are validated on write** with the same parser the engine reads
  them with, so nothing is stored that would silently read as deny-all.

Each write locks the group row it changes, so two administrators cannot
interleave their reach checks.

### The frontend

The template ships no administration UI: roles, resources and design differ per
project, so each builds its own (decided 2026-09-30, `CRADLE-DECISIONS.md` #10). It ships
the project-agnostic layer every such UI needs — `ApiError` (`frontend/src/lib/api.ts`,
keeping the status and the server's `detail`), `useEntitlements()` / `useCan()`
(`frontend/src/lib/entitlements.ts`) and the `RequireCapability` route guard. Its rules,
in `frontend/CLAUDE.md` → "Authorization": hiding is a courtesy and the server decides;
refusals are shown verbatim; the client never re-implements the reach rule.

How to build those screens — the rules, the screens with the capability behind
each control, the BRD → screens mapping — is `docs/guides/AUTHZ-FRONTEND.md`, with
an approved clickable reference at `docs/guides/authz-frontend/reference-prototype.html`
and a playbook at `frontend/.claude/workflows/05-authz-admin.md`. The response
shapes are typed in `frontend/src/types/authz.ts`.

### Bootstrapping the first administrator

In a fresh project nobody holds an `authz_*` capability, so the admin endpoints
are unreachable by design. An operator with database access appoints the first
administrator:

```
make authz-grant EMAIL=you@example.com [GROUP=authz-admins] [TENANT="Garage A"]
```

`TENANT` makes them that tenant's first administrator — the tenant created if
missing, the user placed in it (§3, "Putting people in a tenant"); run it once
per tenant. It creates the group in the user's tenant if missing, grants it every live
`authz_*` capability — and, since 2026-10-03, every `org_*` capability, so the
first administrator can build the organization chart (`VIRTUAL-EMPLOYEES.md`
§2), and since 2026-10-05 the person-side `inbox:*` capabilities (`CRADLE-DECISIONS.md`
#34) — and adds the user — idempotently, and recorded in the audit
log with the operator's OS user as the actor, since it bypasses the service
layer. The user must already have registered. Chosen (2026-09-29) over a config
allow-list, which silently grants the highest privilege and does not revoke when
the entry is removed, and over "first to register", which is a race on any
exposed deployment.

If the user holds a position, the script warns, naming it: a person acting in a seat
has the seat's groups only, so the administrator group does not apply while they do
(`CRADLE-DECISIONS.md` #27, #39). Give the seat the group, or keep administration on an
account with no seat.

**Every access change is kept in full.** Creating and lifting a restriction record
its columns and row condition; deleting a group records its capabilities, members
and restrictions — so who had what can be reconstructed from the audit log after
the rows are gone (2026-10-05, `CRADLE-DECISIONS.md` #39).

**Domain capabilities for the first administrator** (added 2026-10-01,
`CRADLE-DECISIONS.md` #15). The reach rule lets nobody grant what they do not hold, so an
administrator holding only `authz_*` could never put a domain capability into any
group. The operator can give them the project's own capabilities in the same run:

```
make authz-grant EMAIL=you@example.com CAPABILITIES="employee:*,payroll:read"
```

Patterns are an exact key, `resource:*`, or `*` for every live capability. They are
added to the same administrator group, unrestricted, so the administrator can then
build the domain groups in the admin UI — within the reach rule as before. All or
nothing: a pattern matching no live capability (or only retired ones) fails the
run and nothing is granted. The summary lists what was added, with `irreversible`
and `external` capabilities on a line of their own, and the audit record keeps
both the patterns typed and the keys added. Revoking stays in the admin UI.

**`*` and `resource:*` are live patterns** (2026-10-10, `CRADLE-DECISIONS.md` #68; the
pilot's F29). An exact key is granted as itself; a pattern is kept on the group
(`group_capability_patterns`) and matched against the catalog every time
permissions are computed (the `group_grants` view: explicit grants plus what the
patterns match). So an administrator given `*` holds a capability added later — by a
Cradle upgrade, the project's own new capability, a rename — without a re-grant,
and can grant it on at once. A resource pattern compares the whole resource name
(`invoice:*` never reaches `invoice_line:…`), and a retired capability is never
matched. Patterns are added only by `make authz-grant`: the admin API refuses one
(`PUT …/capabilities/*` is a 403). An administrator removes a pattern like a
capability (`DELETE /api/admin/groups/{id}/capabilities/*`), within the reach rule;
a capability a pattern covers cannot be revoked on its own — the refusal names the
pattern. The group's detail lists `patterns`, and each capability's `pattern` (null
when granted explicitly). This is a deliberate exception to "every grant is a
named capability": whoever holds `*` receives new powers, `irreversible` and
`external` ones included, as they appear — give it only to the tenant's
administrators.

---

## 7. The event bus 🟢

Every service function publishes an event, **on success and on failure alike**.
Buddies subscribe to the ones they care about — *"tell me if John views Donald
Trump's record"* — and the audit trail is one subscriber among several rather
than a separate mechanism.

```
  services/  ──emit──▶  event bus  ──┬──▶  audit sink     (Postgres by default)
  (@requires)            (Redis        ├──▶  Buddy subscriptions
                          Streams)     └──▶  future consumers
```

### Events are a side channel around levels 3 and 4 🟢

This is the part that has to be right first. For *"tell me if John views Donald
Trump's record"* to fire, something tells Alice's Buddy about an action on a row
Alice may not be entitled to see. If the payload carries the record, every column
and row restriction in this document is bypassable by subscribing instead of
querying — and invisibly, because no entitlement check ever fails.

Two rules close it:

**Subscription is itself authorized.** "May this principal subscribe to this
event type" is an ordinary entitlement granted through groups. The Buddy already
knows what its owner is permitted, so it refuses to create a subscription that
exceeds it, and the refusal should be explainable rather than a silent no-op.

~~**Events carry references, not data.**~~ *Superseded 2026-09-29 — see
"Data in the body, enforced at delivery" below and `CRADLE-DECISIONS.md` #4.* The
original rule kept record contents off the bus entirely, so a subscriber had to
resolve detail through the service layer. It was safe, but it made events nearly
useless to act on, and it put the whole burden of safety on what the payload
omitted rather than on who receives it.

The judgement call survives the revision: sometimes the *existence* of an access
is itself the sensitive fact, so a subscriber not entitled to the row gets
silence — never "someone accessed a record you cannot see".

### Data in the body, enforced at delivery 🟢

Decided 2026-09-29. An event is an envelope — a **header** of platform facts and
a **body** carrying what the capability returned — and the safety comes from
enforcing authorization on every delivery, per subscription, inside the bus.

```json
{
  "header": {
    "schema": "cradle.event/1",
    "id": "5f0c…e21",
    "type": "employee.update.succeeded",
    "capability": "employee:update",
    "outcome": "succeeded",
    "occurred_at": "2026-09-29T10:14:03.512Z",
    "actor": { "id": "buddy-7", "kind": "agent", "acting_for": "alice-uuid" },
    "tenant_id": null,
    "correlation_id": "req-91ab…",
    "source": "agent.services.employee.commands.update_employee",
    "entity": { "type": "employee", "id": "e-17" },
    "failure": null
  },
  "body": { "id": "e-17", "name": "…", "department": "finance", "salary": 135000 }
}
```

The body is the return value **as the caller saw it** — already projected for the
emitting principal. So a subscriber can never receive more than the caller could
see, and after delivery enforcement receives at most the intersection of the
caller's view and its own. A failed call carries an empty body; `failure` in the
header is the exception class, never its message, since messages quote data. A
return value that cannot be serialized emits an empty body and logs an error —
the call itself is unaffected.

**Two checks, because one is not enough.**

1. **At subscription time — levels 1 and 2.** A subscription belongs to a
   principal (`bus.subscribe(Subscription(name, owner, handler, event_types))`). One the owner is not
   entitled to is refused immediately, with a reason the Buddy can explain. This
   is the fast, user-facing answer.
2. **At delivery time — levels 1 to 4, for every event, for every subscription.**
   The subscription-time check alone is a snapshot, which this design rejects
   everywhere else: a principal who loses a group next week would keep receiving
   what the group allowed; a row predicate depends on data that changes after the
   subscription was made (Donald Trump moves department); and a broad
   subscription ("any employee update") passes level 1 while individual events
   carry columns and rows the subscriber may not see. So before handing an event
   to a subscription, the bus resolves that subscriber's *current* permissions
   and either skips the event or delivers a copy with the denied columns removed.

**Skipping is per subscription, never per event.** The stream holds one copy;
each subscription reads it independently — its own Redis consumer group, its own
in-memory queue. When Alice's subscription may not see an event it is
acknowledged and skipped *for Alice only*; audit and an entitled HR subscriber
receive it as normal. Column stripping builds a new copy for that subscriber;
the stored event is never modified.

```
stream entry (one copy, full body)
   ├─ audit            (system principal)          → full event → transformer → audit_log
   ├─ HR manager       (all employees)             → full event
   └─ Alice            (salary denied, own dept)   → skipped, or delivered without salary
```

**Enforcement lives in the bus, never in each subscriber.** A subscriber that
had to remember to check would make the guarantee a convention. Delivery is one
shared step, used by both adapters, run just before the handler is called.

**What this costs, knowingly:**

- **One permission resolution per event per subscription.** Ten subscriptions on
  a busy event type is ten resolutions per event — served from the in-memory
  cache in the steady state (§2, `CRADLE-DECISIONS.md` #5), so they cost no query.
- **Row predicates evaluated in Python** as well as compiled to SQL, since the
  row being judged is in the body, not in a table.
- **The transport now holds data.** Redis stores full bodies — up to `MAXLEN`,
  persisted to disk — and is filtered on read, not on write. It is secured like
  a database (auth, TLS, restricted network), not treated as a cache.

### The audit transformer 🟢

Audit is subscriber → **transformer** → sink. The transformer decides what the
audit record holds, and it works by **allow-list**: the header and the entity
reference by default, plus any body fields a capability explicitly lists. A
deny-list would let a column added to a return value next year land in the audit
log without anyone having decided it should — and an append-only table is the
worst place to discover that, since a GDPR erasure request then collides with a
store designed never to change.

### Transactions are an aspect too 🟢

`@requires` is AOP around-advice — authorize before, emit after returning or
throwing — so service code contains no event code. The one piece still written by
hand was `publish_after_commit()`. It becomes a `@transactional` decorator that
owns the commit and releases held events after it, discarding successes on
rollback and keeping failures — the same semantics, declared rather than called.

### Emission is automatic 🟢

The same decorator that authorizes also emits. Nothing can be authorized without
being recorded, so the trail is complete by construction rather than by everyone
remembering — the same reasoning that makes registration unforgettable.

Reads are captured as well as writes (decided 2026-09-28), which is what makes
the "who viewed this record" case work at all.

### The event catalog 🟢

Administrators need to see every event the system *can* emit, the same way they
see every entitlement. That makes event types a **registered, discoverable
thing** rather than strings that only appear at runtime.

Most of the catalog is derived: a capability keyed `employee:read` emits
`employee.read.succeeded` and `employee.read.failed`, so `register_functions.py`
generates those entries alongside the capabilities themselves and reconciles them
into `system_events` by the same mechanism, with the same retire-not-delete rule.
Events with no capability behind them — startup, authentication failure, agent
lifecycle — are declared explicitly and reconciled identically.

The catalog is also what makes subscription authorization possible at all:
granting "may subscribe to `employee.read`" requires the event type to exist as
something grantable, rather than being an arbitrary string a subscriber invents.

### Transport: Redis Streams, not Pub/Sub 🟢

Redis Pub/Sub is fire-and-forget: no persistence, no replay, and a subscriber
that is down when an event fires never sees it. With audit as a subscriber that
means an audit outage permanently loses records, precisely during the incidents
the records exist for. **Redis Streams** (`XADD` / `XREADGROUP`) gives a
persistent log, consumer groups, acknowledgement and replay.

The bus is a *buffer*, not the record — cap it with `MAXLEN` and let each sink
own its own retention. Delivery is at-least-once, so subscribers must be
idempotent.

**The bus is a seam, with an in-process default.** A real project runs Redis in
its dev stack alongside PostgreSQL, but the template must still start with
nothing but Python — the same principle that kept single-fabric agents
database-free. `EventBus` is an interface; the in-process implementation is the
default, and Redis Streams is the adapter a real deployment configures.

### The audit sink is pluggable 🟢

Audit subscribes to the bus, transforms if needed, and persists. **PostgreSQL is
the default**; a project may swap in Elasticsearch or anything else behind the
same `AuditSink` seam. Append-only, never updated or deleted, with a retention
policy — which is also the answer to `AGENT.md §10`'s currently-open "audit
logging: who logs what, where stored, retention".

### Durability: direct publish, deliberately 🟢

Decided 2026-09-28: **no outbox.** Recording evidence on reads as well as writes
makes the extra transactional IO too expensive, and the residual risk is
accepted — a crash between commit and publish leaves an action real but
unrecorded.

Four things keep that risk small rather than merely accepted:

**Publish after commit, never before.** Publishing first would emit events for
transactions that later roll back. A *missing* event is a gap; a *phantom* event
is a lie — evidence of something that never happened. For an audit trail the
second failure is far worse than the first, so the ordering is not negotiable.

**A failed publish is logged loudly, never swallowed.** If the bus is
unreachable the event is lost, but the application log must say so. Otherwise a
broken bus is indistinguishable from a quiet period, and the gap is undetectable
after the fact.

**Publishing never blocks the caller.** Emission hands off to a queue drained by
a background task; a slow or unreachable subscriber must not slow the service
function that emitted, and must never fail it. An event that cannot be delivered
is dropped and logged, not retried into the request path.

**The bus is bounded.** In-memory queues and Redis streams both need a cap, so a
stalled consumer degrades by dropping the oldest events rather than by consuming
all available memory.

### Selecting the implementation 🟢

`EVENT_BUS=memory|redis` in `.env`, resolved by a factory — the same pattern as
`make_handler(settings)` in `agent/chat.py`, which already picks `EchoHandler`
or the SDK handler from configuration. Development and small projects run
in-memory and need no Redis at all; a real deployment sets `redis` and runs it in
the dev stack alongside PostgreSQL. `AUDIT_SINK` selects its store the same way,
PostgreSQL by default.

**The in-memory implementation is single-process.** With more than one uvicorn
worker or more than one replica, subscribers in other processes never see the
events — which makes it a development and small-single-process-project choice,
not a small-deployment one. That constraint belongs in the `.env` comment, where
someone choosing it will actually read it.

**Both implementations should behave alike where it matters.** Redis Streams
gives at-least-once delivery, so subscribers must be idempotent — and if the
in-memory bus delivers exactly once, no dev environment ever exercises that
requirement and the bug surfaces only in production. The in-memory adapter should
therefore redeliver on subscriber failure too. This is the same reasoning behind
`docker-compose.dev.yml` existing at all: the dev path should fail the way the
real one does.

### As built 🟢

Major Tasks 5 and 5b. `agent/events/` is a package of its own rather than part
of `authz/`: the bus outlives authorization's use of it, and Buddy subscriptions
will consume it without touching a permission.

| Module | What it holds |
|---|---|
| `event.py` | The envelope — `Header` (with `Actor`, `EntityRef`), `Event`, the `EventBus` protocol, `DeliveryPolicy` |
| `body.py` | Return value → JSON body |
| `delivery.py` | `Subscription`, `SystemOwner`, `DeliveryGate` — both checks |
| `emission.py` | What `@requires` calls; `held_until_commit()` under `@transactional` |
| `correlation.py` | The correlation id; `agent/routes/correlation.py` is its HTTP middleware |
| `memory.py`, `redis_streams.py` | The two adapters |
| `audit.py` | `AuditTransformer`, `AuditSink`, `PostgresAuditSink`, the `audit_log` table |
| `factory.py` | `make_event_bus(settings, resolver)` |

**Declaring what an event references.** `@requires(..., entity="employee_id")`
names the argument holding the record's id; `entity_from_result="id"` names the
field of the return value, for calls that *create* a record — a transfer's
reference is the transfer. At most one of the two, checked at decoration. Either
way the header's `entity.type` is the capability's resource, which is what
permissions are keyed on. A denial emits too, as a `failed` event with
`failure="NotPermitted"`.

**The body contract** (`body.py`). Converted once, at emission, to plain JSON
types. `Decimal` becomes a *string* — a float would silently change an amount.
Dates and times become ISO strings, UUIDs strings, enums their value;
dataclasses and Pydantic models their fields; sets are sorted. Anything else
emits an empty body and logs an error, never failing the call.

**What the delivery gate decides** (`delivery.py`), per subscription, before the
handler runs:

- an event type the subscription did not ask for — skipped;
- a `SystemOwner` — delivered whole, as its own deep copy, since subscribers on
  the in-memory bus otherwise share one object;
- a different tenant from the owner's — skipped, whatever the grants say;
- the owner's *current* permissions lack the capability — skipped;
- a single-row body the owner's row filter excludes — skipped;
- a list body — excluded rows dropped; if rows existed and none survive,
  skipped, because "someone listed records you cannot see" is itself the
  disclosure;
- a body a row filter cannot judge — none (a failed call), a scalar — skipped
  when a row filter applies at all;
- otherwise delivered with denied columns stripped, top-level keys only, exactly
  as `permissions.project` does for a query.

A failed permission lookup *raises* inside the delivery attempt, so the bus
retries it like a failing handler rather than deciding anything during a
database outage.

**Row filters on a body** are judged by `RowFilter.admits` — the Python twin of
`compile_filter` — through `agent/authz/row_match.py`. A body has lost its
column types (money is `"95000.00"`, a timestamp an ISO string, and a predicate
value from `jsonb` may be a string too), so one pair of values can mean
different things as text, as numbers or as instants: `"95000.00" <> "95000"` is
true as text and false as numbers. The rule is **admit only when every plausible
reading admits**, and deny when there is none. Ambiguity therefore costs a
missed delivery and can never leak — `eq` and `ne` both deny when the readings
disagree. A number against a numeric string is read as numbers, the way
PostgreSQL casts. A test runs every operator, NULL cases, money and timestamps
through both evaluators against PostgreSQL: identical wherever the types are
unambiguous, and Python never admitting more where they are not.

Two consequences for whoever writes restrictions:

- **Write timestamp predicates in UTC** (`"2026-09-29T05:00:00+00:00"`). Bodies
  carry every aware timestamp normalized to UTC, so a UTC predicate reads the
  same as text and as time and is judged exactly; any other offset is
  ambiguous and denies.
- **List values must share one type** (`[95000, 120000]`, not `[95000, 9.5]`).
  The driver cannot bind a mixed-type array, so the SQL would never run; such a
  predicate is refused when read, and becomes deny-all in both places.

**Subscribe time.** A `SystemOwner` may subscribe to everything. A principal
must name its event types, each must be a real event key, and its current
permissions must hold the capability behind each — **or, since 2026-10-04
(`CRADLE-DECISIONS.md` #32, `EVENT-DRIVEN-WORK.md` §2), any `read`-class capability on
the same resource, for `succeeded` events only**: hearing that a record changed
is reading it, and a failed attempt is history about people, not record data.
The same rule is applied on every delivery. A refusal carries a reason naming
what was refused. Without a resolver — single-fabric mode, no database —
no principal can subscribe at all.

**Transactions.** `@transactional` (`agent/transactions.py`) opens a connection
from the installed pool, commits on return, rolls back on raise, and holds every
event emitted inside until the outcome is known: released after commit; on
rollback, successes discarded and failures kept. Nested calls join the
outermost. Services read the connection with `transactions.connection()`, which
raises outside a transaction — ambient, unlike the principal, because forgetting
it fails closed rather than open.

**Correlation.** Each HTTP request runs in one correlation scope (a well-formed
inbound `X-Request-ID` is adopted, anything else replaced, and the id echoed on
the response); outside a request the outermost capability call opens one. Every
event from one request, nested capabilities included, shares the id.

**Delivery mechanics** (`DeliveryPolicy`): both buses retry a failing subscriber
up to `max_attempts` (default 5), then drop the event for that subscriber and
log at error, so a poison event cannot wedge everything behind it. In memory,
each subscription is its own bounded queue and thread — the analogue of a Redis
consumer group. On Redis, a failed event stays pending and is reclaimed with
`XAUTOCLAIM` once idle for the retry delay, by this process or another
replica's consumer in the same group. A new consumer group starts at `$`, not
`0`: a subscription begins now rather than replaying what the capped stream held
before it existed.

**The audit table** is `audit_log`, keyed on the event id with `ON CONFLICT DO
NOTHING`, which is what makes at-least-once delivery safe to persist. It keeps
the header, a `result_count` for list results — how many rows came back is what
reveals a bulk pull — and `details`, holding only the body fields declared with
`@requires(..., audit_fields=(...))`. A trigger rejects `UPDATE`; `DELETE` stays
possible for retention, whose period is a project decision for `AGENT.md §10`:
`AUDIT_RETENTION_DAYS` turns on the retention job (`agent/events/retention.py`),
which deletes the oldest records in batches.
Identifiers are `TEXT`, not `UUID`: the audit trail must accept a malformed
caller, since that call is the one worth keeping.

**Configuration**: `EVENT_BUS=memory|redis`, `REDIS_URL`, `EVENT_BUS_MAXLEN`,
`AUDIT_SINK=postgres|none`. Single-fabric mode still runs an in-memory bus, with
no audit subscriber and no resolver because it has no database — `make dev`
needs nothing but Python. The lifespan closes the bus before the pool, so the
audit sink can drain through a live connection.

**Known limits, deliberately left:**

- **Bodies are judged as a row or a list of rows.** A paginated wrapper such as
  `{"items": [...], "total": 250}` is one mapping with no row fields, so a
  subscriber with a row filter on that resource never receives it — failing
  closed. A declaration naming where the rows are (`rows="items"`) is the fix if
  a project needs it.
- **Column stripping is top-level only**, matching `project`. A nested object
  carrying a denied field is delivered as-is.
- **Cost**: one permission resolution per event per principal subscription,
  answered from the per-process cache (§2) — no query in the steady state.
- **Buffers are bounded by count, not bytes.** `EVENT_BUS_MAXLEN` caps how many
  events wait, not how large their bodies are, and the Redis stream always holds
  about the last `MAXLEN` entries, bodies included. Run Redis with `maxmemory`
  set. There is no per-body size cap.
- **The in-memory bus is for development and small single-process projects**,
  and accepts two further limits there (decided 2026-09-29): concurrent
  publishers can reach different subscriptions in different orders, since the
  fan-out does not hold the lock; and every subscription queues every event
  type, filtering only at delivery. Redis Streams has neither — one ordered log,
  read by each consumer group.
- **Schema is created at startup**, so the app's database user needs rights to
  create tables, functions and triggers. A deployment whose app user lacks them
  fails at startup naming the permission error; applying `_SCHEMA` separately as
  a privileged user is the workaround until a project needs a dedicated path.

---

## 8. The build gates 🟢

Built as hardening Task 9 (`backend/scripts/audit_authz.py`, documented in
`docs/protocols/HARDENING-TASKS.md`). The developer asked for Java-style
compilation enforcement run repeatedly during development; `make audit` is that —
every check reads the source without importing it and fails the build.

| Check | Fails when |
|---|---|
| 9a Adapter isolation | A route, toolkit or `tools.py` touches the database itself |
| 9b Service entry points | A public service function lacks `@requires`, or does not take `principal` first |
| 9c Registration | `registry.json` and the `@requires` declarations disagree, in either direction |
| 9d Risk floor | A declared `risk_class` is lower than the body evidences — a `read` that writes or calls out |
| 9e No HTTP in services | `fastapi`, `starlette` or `HTTPException` appears under `services/` |
| 9f Tools are capabilities | A tool in `tools.py` or `toolkits/` other than a listed memory tool does not reach a `@requires` function — so the capability catalog plus the memory tools is the whole of what anyone can do (added 2026-10-01, `CRADLE-DECISIONS.md` #14) |

**9a is scoped to adapters, not "everything outside services/"** (decided while
building it, 2026-09-29). The framework's own machinery — `authz/`, `events/`,
`db.py`, `transactions.py`, `server.py` — is what does the guarding and must
touch the pool; exempting it all would have made the list noise. The invariant
that matters is that the adapters — routes, toolkits, tools — reach data only
through a capability.

**Skip cleanly without services.** Every check is a no-op when there is no
`services/`, the way `check_sse_proxy_buffering` skips without an `nginx.conf`.
Since Task 6 the template ships `services/authz_admin/`, so the gates run against
the framework's own code from day one.

**Exemptions are declarative.** `auth_routes.py` legitimately touches the
database with no principal, because register and login run *before* one exists:
`[tool.cradle.authz] adapter_db_access` in `pyproject.toml`, exactly like
`[tool.cradle.auth] public_routes`. The same change taught Task 5 to skip routes
on a router declared in `single_fabric_routers`, retiring its long-standing false
positive on the anonymous single-fabric `GET /api/me`.

**9d is a floor, read syntactically.** It follows module-local helpers but not
calls into other modules, and it cannot prove a function *doesn't* write — only
that one visibly does. It makes a wrong label a build failure; it does not make
a right label a proof.

---

## 9. What we rejected, and why 🟢

**Cedar** (and OPA, OpenFGA, SpiceDB, Casbin, Oso). Cedar is the strongest of
them — `forbid` always beats `permit`, which maps onto hard gates, and its
policies are statically analyzable, which matters when a model writes them. But
it can only answer yes/no, so it cannot express levels 3 and 4; row filtering
needs a `WHERE` clause, not a decision. It would be one component behind the
`authorize()` seam at most, never the framework. `cedarpy` 4.12.1 is installable
with a prebuilt Windows wheel but is community-maintained, which is a real
supply risk for something every downstream project inherits.

**Database-first enforcement (RLS).** Deferred, not rejected — see §1.

**Owner-chosen attenuation.** Dropped: incompatible with group-based grants.

**Ambient principal context.** Rejected: fails open when forgotten.

---

## 10. Resolved, and what is still open

**Resolved 2026-09-28:**

- **Principal-level restrictions tighten only.** A genuine exception is handled
  with a group, not a per-principal grant.
- **Groups are the only grant path**, and a principal may belong to many. No
  direct principal-to-function grants.
- **Agents never exceed their caller.** Non-Buddy agents (background
  reconciliation, data science) are out of scope entirely — see §2.
- **Risk classification: code declares, static analysis floors, registry may
  raise.** Never lowered from either side.
- **Tenancy: yes**, some Cradle applications will be multi-tenant. Carried as a
  nullable `tenant_id` so single-tenant applications ignore it. **The risk this
  creates:** a dimension that most applications leave null is a dimension whose
  multi-tenant path is under-exercised, and tenant isolation bugs are the worst
  kind to find late. The test suite needs a genuinely multi-tenant case from the
  first commit, not once someone needs it. Since 2026-10-08 a project can reach
  that case too: tenants, the operator's `TENANT=`, invitations joined once the
  application verifies the email (§3, `CRADLE-DECISIONS.md` #52, #53).
- **Revocation and memory: not a concern, by design.** The fabric is cognitive
  memory, not an enterprise data store — see §11.

- **Restrictions compose least-restrictively across groups.** Grants union, and
  so do permissions: if any of a principal's groups permits `salary`, they see
  it. Adding a group therefore never takes anything away — the behaviour every
  admin expects — and principal-level restrictions remain the single place
  access is ever narrowed.
- **Special agents are gated at the agent, not inside it**, with an audit trail
  as the control. See §2.
- **Every service function emits an event**, on success and failure, reads
  included. Subscription is an entitlement; payloads carry references, not data.
  Transport is Redis Streams behind an `EventBus` seam with an in-process
  default; audit is one subscriber among several, persisting to PostgreSQL by
  default behind a swappable `AuditSink`. See §7.
- **Revised 2026-09-29: events carry data, enforced at delivery.** A header/body
  envelope with the caller's projected return value in the body. Subscriptions
  belong to a principal, checked at subscribe time (levels 1–2) and again on
  every delivery (levels 1–4), per subscription, inside the bus. Audit gains an
  allow-list transformer. Supersedes "payloads carry references, not data" above.
  See §7 and `CRADLE-DECISIONS.md` #4.

- **Event durability: direct publish, no outbox.** The transactional IO of an
  outbox is not worth it when reads are recorded too; the crash window is
  accepted, bounded by publish-after-commit and loud logging of failed
  publishes. See §7.

**Not built in this phase, deliberately:**

- ~~**Agent principals and the tool adapter.**~~ Built 2026-10-03 with agent
  seats: delegation storage, live `effective(buddy)` resolution and the adapter
  (`VIRTUAL-EMPLOYEES.md` §4 "As built"). The owner's delegation screen is the
  frontend phase.
- ~~**Risk-class enforcement for agents** (§5).~~ Built 2026-10-04 with the inbox:
  irreversible and unclassified calls go to a person to confirm, external ones
  unless pre-authorized (`INBOX.md` §3). Still not built: the registry override
  that raises a capability's risk class from the database.
- **Special agents** and their gating (§2), and the audited exception path for
  their direct database access — which is also the trigger for PostgreSQL RLS.
- ~~**A subscription surface.**~~ Built 2026-10-04 for agent seats: their managers
  declare them (`/api/org/agents/{id}/subscriptions`, `EVENT-DRIVEN-WORK.md` §3).
  People and Buddies still have no subscription endpoint; theirs are created in
  code.
- ~~**Audit retention.**~~ Built 2026-10-05: set `AUDIT_RETENTION_DAYS` and a job
  on the job runner deletes older records in batches, by when the action
  happened (`agent/events/retention.py`). It is `0` — keep everything — until the
  project sets the period from its BRD (`AGENT.md §10`); the template never picks
  one. The case journal is kept by design.
- **Accepted limits** listed in §7 "As built": count-bounded buffers — with, since
  2026-10-04, a 64 KB cap per body, larger bodies published as a marker
  (`EVENT-DRIVEN-WORK.md`), the in-memory bus's ordering and per-type queueing,
  top-level-only column stripping, and paginated wrapper bodies failing closed
  for row-filtered subscribers.

---

## 11. Not in scope

**The memory fabric.** Fabrics are 1:1 with agents, so isolation is structural
rather than policy-driven. The fabric is first of all **cognitive** memory — the
concepts, patterns and tool associations an agent accumulates in order to work
better: *"transfers go through the transfer tool, and here is the exception I hit
last time"*. The project's tables, read through the services, are the **primary**
source of business records. Business data **may** also go into an agent's fabric
where it helps that agent — *"this customer always pays on the 5th"* — as a
per-agent balance recorded in AGENT.md §6, not a hard gate (2026-10-09,
`CRADLE-DECISIONS.md` #57).

That makes what reaches a fabric a memory-engineering choice, with one consequence
worth stating plainly: the authorization framework does not filter or revoke what
an agent remembers. Column restrictions, row filters and revocations apply to the
records; a fact copied into memory stays there, and anyone who may talk to that
agent may hear it. So §6 says, per agent, what it may remember and who may talk to
it — and a project keeps that list deliberate.

**Authentication.** Already built and not under review here.

**The multi-agent architecture itself.** This design assumes agents are
principals, but *what an agent is* in the new architecture is settled elsewhere —
`VIRTUAL-EMPLOYEES.md` — which overturned `CLAUDE.md`'s "No agent-network module
in Cradle" and the meaning of `AGENT.md`'s `networked` (`CRADLE-DECISIONS.md` #17; the
text changed 2026-10-03, with the organization chart, and the key was retired
2026-10-06, `CRADLE-DECISIONS.md` #42).
