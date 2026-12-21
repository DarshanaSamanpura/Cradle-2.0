# AUTHZ-FRONTEND.md — building a project's authorization UI

> **Audience:** a coding agent (or developer) in a Cradle project that runs in
> **per-user mode** and needs screens for its authorization framework. Read
> `frontend/CLAUDE.md` → "Authorization" first; this guide builds on it. The
> step-by-step playbook is `frontend/.claude/workflows/05-authz-admin.md`. The rules
> every project's screens keep — and how `make audit` Task 10 checks them — are in
> `docs/guides/FRONTEND-CONFORMANCE.md`; the rule IDs (F1…) below point there.

The template ships **no** authorization UI (`docs/decisions/CRADLE-DECISIONS.md` #10):
roles, resources and design differ per project, so a built UI would mostly be
deleted. It ships the backend endpoints, a thin shared frontend layer, the
response types, a reference prototype, and this guide. You build the screens your
BRD needs, from those parts, following the rules below.

---

## 1. What you have to build with

| Part | Where | What it gives you |
|---|---|---|
| Endpoints | `docs/reference/AUTHORIZATION.md` §6a | `/api/me/entitlements` and every `/api/admin/*` read and write |
| `apiRequest`, `ApiError` | `frontend/src/lib/api.ts` | the one request function; failures carry `status`, the server's own `detail`, `code`, and `capability` on a plain "not permitted" |
| `Refusal` | `frontend/src/components/Refusal.tsx` | renders any failure by rules 3 and 4 below — use it, don't write your own |
| `useAccessMutation` | `frontend/src/lib/access.ts` | a mutation that also refreshes entitlements — every grant, member and restriction write (rule 6) |
| `useEntitlements()`, `useCan()`, `ENTITLEMENTS_KEY` | `frontend/src/lib/entitlements.ts` | what the signed-in user may do; false while loading |
| `RequireCapability` | `frontend/src/components/RequireCapability.tsx` | route guard that redirects, never shows a 403 page |
| Response types | `frontend/src/types/authz.ts` | every admin response shape, `RestrictionCreate`, `PREDICATE_OPS` |
| Reference prototype | `docs/guides/authz-frontend/reference-prototype.html` | the approved screens, clickable, with design notes; open it in a browser |
| Components | `frontend/src/components/ui/` | Dialog, Tabs, Badge, Alert, Select… — build from these |

The prototype is a **design reference, not code**. Its data is mock, and its
"mock backend" re-implements the reach rule only so the page can play the
server's part. Copy its layout, wording and behaviour; never its server logic.

---

## 2. The rules

These hold in every project. A screen that breaks one is wrong even if it works.
Where a rule has a building block and a check, its ID is in brackets.

1. **The server decides.** Hiding a control the user cannot use is a courtesy;
   the endpoint checks again. Gate with `useCan(capability)` on the exact
   capability the action's endpoint requires (§6a tables) — not a role name, not
   "is admin". Guard routes with `RequireCapability` [F4, F5].
2. **Never re-implement the reach rule** ("a group must stay within your reach").
   Offer the action, let the server refuse, show why. A second implementation
   drifts from `services/authz_admin/_reach.py`, and the server's reason is better
   than anything the client could compute.
3. **Show refusals verbatim, with `<Refusal>`** [F3]. On 403, 409 and 422 it renders `err.detail` exactly —
   it is written for a human (`cannot grant payroll:run: the group would be beyond
   your reach — it grants capabilities you do not hold: payroll:run`). For a plain
   `"not permitted"` 403, say which capability is missing (`err.capability`). Keep
   the dialog open so the user can change their input. A 422 from FastAPI's own
   request validation (an empty name, a bad `scope`) arrives as a list;
   `ApiError` already turns it into `field: message` text.
4. **404 says only "not found".** It also covers another tenant's records; the UI
   must not hint that something exists. `<Refusal>` does this [F3].
5. **Never add members or targets by pasting an id.** Search people by email
   (`GET /api/admin/principals?q=`, prefix, debounced, paged like every list). In a
   multi-tenant project people arrive by invitation (`/api/admin/invitations`,
   `AUTHORIZATION.md` §3) and join once the application has verified their email;
   when your verification flow completes, call `POST /api/me/invitation` and then
   refetch the person's entitlements.
6. **After any write that can change access** — groups, grants, members,
   restrictions — invalidate your admin queries **and** `ENTITLEMENTS_KEY`: an
   administrator may have just changed their own access. `useAccessMutation` does
   both [F6].
7. **A restriction holds one row condition.** `row_predicate` is a single
   `{field, op, value}` with `op` from `PREDICATE_OPS` — never SQL, never a nested
   expression. A second condition is a second restriction on the same resource
   (all apply). "Sales or support" is one condition: `department in [sales,
   support]`. The server checks the **shape** with the engine's own parser and
   shows its 422 reason verbatim — but it does not check that the resource is one
   any capability uses, that the column exists, or that the value fits its type.
   A typo is stored and silently matches nothing. So offer the resource as a
   choice derived from the capability keys (`employee` from `employee:read`) rather
   than free text, and ask the project which columns each resource has.
8. **A tool comes with its capability.** Every tool except the memory tools is
   backed by one (`make audit` Task 9f), and that capability is granted to
   **people's groups** like any other — including tool-kind ones such as
   `reminder:send_sms`, which the grant picker offers like the rest. A person's
   assistant uses it on their behalf; an agent seat gets it only by delegation from
   the seat above (`VIRTUAL-EMPLOYEES-FRONTEND.md`). Never build a separate "grant
   this tool" control.
9. **Per-user mode only.** Register admin routes only when `GET /api/health`
   reports `fabric_strategy: "per-user"`; a single-fabric agent has no principals.

---

## 3. From the BRD to screens

The BRD (`AGENT.md` §3, §10) decides which screens a project needs and how they
are labelled. Translate it like this — and ask, as a 🔴 in §14, where it is silent:

| The BRD says | Becomes |
|---|---|
| Kinds of user and what each may do (§3, §10 Access) | The groups to create. Bootstrap the first administrator with the domain capabilities they will hand out — `make authz-grant EMAIL=… CAPABILITIES="appointment:*,roster:*"` (the reach rule lets nobody grant what they do not hold) — then build the groups in the admin UI, or in an idempotent project script if they must exist on every deployment |
| Who administers access, and how many of them | Whether you need the write side at all. A project whose groups never change after setup may ship read-only admin screens plus My access |
| Fields hidden from some users (§10) | Column restrictions — the restriction form's "hide columns", seeded per group |
| Records visible only to some (§10) | Row restrictions — the one-condition editor |
| Several organisations (§10 tenancy) | Nothing extra in the UI: the server already scopes every list to the caller's tenant. Never add a tenant switcher |
| Actions that must never happen, or only with a human's confirmation (§10 hard gates) | Risk classes, shown distinctly wherever a capability is granted. For agents the gate is built: an `irreversible` call, or an `external` one not pre-authorized, becomes an inbox item a person decides (`INBOX.md`, `VIRTUAL-EMPLOYEES-FRONTEND.md`). For people a badge is not a gate: "a person must confirm before another person acts" is a flow the project builds. A "never" means no group grants it — say so in §14 |
| Records a user may see because they are *theirs* ("own patients", "own appointments") | Not a restriction: a predicate's value is a fixed literal and cannot say "the caller". It belongs in the service's query. Raise it in §14 |
| A rule that differs per user only by a value ("their own clinic") | One group per value, each carrying the row restriction — fails closed. Not one group plus a personal restriction on each member: forgetting it for a new member silently shows them everything |
| How long actions must stay traceable (§10 Audit) | Backend configuration of `audit_log` retention, not a screen |
| Domain words (§4) | Labels. Say "payroll runner", not `payroll-runners`, where the BRD has a name for it; keep capability keys in a monospace secondary line |

**Seats change whose groups count.** When the project models an organization chart,
groups bind to *positions*, not people: add the position to the group (the People
search finds positions by a word of their title, `kind: "position"`). A person acting
in a seat has **the seat's groups only** — their own memberships, the first
administrator's `authz-admins` included, do not apply while they do
(`VIRTUAL-EMPLOYEES.md` §2, `CRADLE-DECISIONS.md` #27). So give an administrator's seat the
admin group, or keep administration on an account that holds no seat;
`make authz-grant` warns when the person it grants holds one. Group members can
therefore be positions, listed by `title`.

**Know the semantics before you promise anything.** Grants union across a
person's groups, and so do permissions: a column is hidden only if *every* group
granting its resource hides it, and rows pass if *any* granting group's conditions
hold. There is no deny grant, so a §10 "never" holds only while no group a person
belongs to grants it unrestricted.

**Restrictions are per resource, not per capability.** A restriction on a group
applies to every capability that group grants on that resource — and because a
person's groups union, any *other* group of theirs that grants the same resource
unrestricted lifts it. Two consequences a plan must face:
- A role group ("Partners", granting `matter:update`) and a visibility group
  ("Litigation", with `matter.practice_group = litigation`) do not combine into
  "partners see only litigation": the role group's unrestricted grant wins. Put the
  resource's capabilities only on groups that carry its restriction — which often
  means role × value groups ("Litigation partners").
- A column restriction does something only on a resource some capability reads and
  `project()`s. If the BRD hides a field on a resource no capability names, the
  project must add the capability (and its service must apply the restriction) —
  raise it in §14 rather than creating a restriction that matches nothing.
Create a group's restriction before granting it or adding members, so it is never
briefly unrestricted.

**The administrator holds what they hand out.** The reach rule lets nobody grant
what they do not hold, so whoever grants an `irreversible` or `external` capability
(a trust transfer, a client invoice) can also use it. That is deliberate (`CRADLE-DECISIONS.md`
#15); if the BRD says the administrator must not be able to act, it needs a separate
person to grant those, or a project extension — raise it in §14. And a restriction takes effect only where the
project's services apply it (`compile_filter`, `project` in `agent/authz/permissions.py`)
— on writes as well as reads. A UI can show a restriction that nothing enforces.

**"Own records" is a query, not a restriction.** A predicate's value is a fixed
literal, so a group restriction cannot say "the caller". A *principal-scope*
restriction can narrow one person to a literal ("department = 12"), which is how one
seat is narrowed; "each sees their own" across many people belongs in the service's
query.

**Every access change is kept in the audit trail in full** — a restriction's columns
and row condition when created and when lifted, a deleted group's capabilities,
members and restrictions — so it can be reconstructed later. How long is one setting
for the whole audit log (`AUDIT_RETENTION_DAYS`), not a screen.

**Project scope: extend the framework, don't bypass it.** The Cradle framework is
the contract every project complies with; it does not try to cover every policy.
Administrators holding what they grant (the reach rule), per-user values in a
condition, a deny that beats a grant, checking restrictions against a project's
real columns — where a BRD needs one of these, the project extends the framework
(a new capability, a service that scopes its own query, its own validation) rather
than working around it. Raise it with the developer before building.

**Which screens.** My access is always worth building: every signed-in user can
see what they may do and why something is hidden. Groups, group detail and People
are the core of administration. The Capabilities catalog and Events pages are for
projects with enough capabilities that an administrator needs to look things up;
a small project can link capability keys to nothing and skip them.

---

## 4. The screens

Each screen below names the endpoint behind it and the capability that gates it.
Gate the route with `RequireCapability` and each control with `useCan`. The
reference prototype shows every one; its design notes (the dashed NOTE boxes)
mark where a rule above applies.

### My access — every signed-in user
`GET /api/me/entitlements` (no capability). Per resource, in sentences: what they
can do (`employee — list, read`), what is hidden (`Hidden from you: ssn,
bank_account`), and which rows they see. Entitlements say *what* is hidden, not which
group hides it; if the page should say who to ask, that is a contact the project
configures. If the person acts in a seat (`seat_id`), say so: what they see is the
seat's. Render a `RowFilter` as: every `all_of`
condition, and — when `any_of` is non-empty — at least one of its alternatives
(each alternative is one group's conditions). Show administration capabilities
separately. End with who to ask if something is missing.

Agent seats — what a manager delegates to the agents beneath them — are their own
screens, in `VIRTUAL-EMPLOYEES-FRONTEND.md`; My access shows only the person's own.

### Groups — `authz_group:list`
List: name, description, member count, capability count. (The list endpoint does
not return restrictions; showing them per row costs a detail request per group.) "New group" (`authz_group:create`) opens a name + description dialog;
409 shows inline on the name field.

### Group detail — `authz_group:read`
Three sections, each with its own write controls:
- **Capabilities** — key and retired flag come with the group; risk and
  description need a join with `GET /api/admin/capabilities`, so this section and
  the grant picker also need `authz_capability:list` (show keys alone without it).
  Retired ones flagged (show them so they can be revoked; never offer them). Grant
  (`authz_grant:add`): a searchable picker of non-retired capabilities. Marking the
  ones the administrator does not hold (`useHeldCapabilities()`) is
  information, not a prediction — still offer them and let the server answer
  (rule 2). Revoke per row
  (`authz_grant:remove`). Granting an `irreversible` or `external` capability must
  read as a deliberate choice — say so on the confirm button.
- **Members** — by email, agents labelled with their owner. Add
  (`authz_member:add`) by email search (rule 5); remove per row
  (`authz_member:remove`).
- **Restrictions** — per resource: hidden columns, and the one row condition in
  words. Add (`authz_restriction:create`, the form below); lift per row
  (`authz_restriction:delete`).

Rename (`authz_group:update`) and delete (`authz_group:delete`, confirm dialog
stating that grants, memberships and restrictions go with it).

### Restriction form — group or person
Resource (the part of a capability key before the colon), hidden columns as chips,
and at most one row condition: field, operator (`PREDICATE_OPS`, worded — `is`,
`is one of`, `is empty`…), value (a list for `in`/`not_in`, none for the null
operators). Show the result in plain words and, collapsed, the exact request body.
Rule 7 applies.

### People — `authz_principal:list`
**A list first, search on top — never an empty screen.** Everyone in the tenant, a
page at a time (`usePagedList` from `lib/paging.ts` on `GET /api/admin/principals`,
"Load more" while `hasMore`), with the count from `total`; typing filters the same
list by email prefix or a word of a position's title. Each row shows its group names
(names only — open the person to link to their groups). Detail (`authz_principal:read`): groups
(membership is changed on the group's page) and **personal restrictions**, which
only ever narrow. Lifting someone's restriction is refused if the administrator is
restricted on that resource themselves — show the refusal.

**Every list on these screens is paged** (`CRADLE-DECISIONS.md` #78): People, Groups,
Invitations, Capabilities (with `?q=` on key or description), Events (likewise) and
Tools answer `{items, next_cursor}` — read them with `usePagedList`, never as an
array, and offer the next page [F12].

### Capabilities — `authz_capability:list`, detail `authz_capability:read`
**One catalog**: `GET /api/admin/capabilities` joined with `GET /api/admin/tools`
(`authz_tool:list`) on the client. Columns: name, kind, used by, risk, number of
granting groups — counted from `GET /api/admin/groups` (each group lists its
capability keys), so that column needs `authz_group:list`. Derive the kind:

| Kind | Rows | Used by |
|---|---|---|
| Service | capabilities with `kind: "service"` | "People" — or "People and assistants" when a tool's `capability` names it |
| Special tool | capabilities with `kind: "tool"` | "Assistants" |
| Memory tool | tools with `capability: null` — the memory tools, `memory_anchor`, and HippoDb's `discover_more_tools` | "Every assistant"; no risk, never granted |

A filter by kind, a text filter, a "show retired" switch. The detail page shows
what it does (risk in words, who uses it, which record it acts on, what the audit
log keeps), the **assistant tool** that wraps it (what the model is told, the
concepts that surface it), the groups granting it with their restrictions on its
resource, its two events, siblings on the same resource, and the registry entry.
A memory tool's detail shows its description, parameters and when it is offered.
Do not show source code.

### Events — `authz_event:list`, detail `authz_event:read`
List by publishing capability, each with its `succeeded` and `failed` events.
Detail: what it carries (a failed event carries no result), the record it is
about, what the audit log keeps, **who may subscribe** (groups holding the source
capability, with what their restrictions strip from the copy), and the paired
outcome. Say plainly that subscriptions live in code, so this shows who *may*
subscribe, not who *does*.

---

## 5. Data layer

Follow `frontend/CLAUDE.md`: per-page `api.ts` and `hooks.ts`, TanStack Query,
types from `src/types/authz.ts`, requests through `apiRequest` (`lib/api.ts`) so
failures arrive as `ApiError`, shown with `<Refusal>`; every write through
`useAccessMutation` with `invalidate: [["authz"]]`.

- **Query keys** under one root, e.g. `["authz", "groups"]`, `["authz", "group",
  id]`, so one `invalidateQueries({ queryKey: ["authz"] })` refreshes the lot —
  plus `ENTITLEMENTS_KEY` (rule 6).
- **Writes return little.** Grants and memberships answer 204; refetch rather than
  patching the cache by hand.
- **Capability keys in paths** contain `:` — `encodeURIComponent` them
  (`/capabilities/${encodeURIComponent(key)}`).
- **Search** for people is debounced (~200 ms) and only runs with a non-empty query.
- **The catalog join** is two queries and a `useMemo`; it needs no endpoint of its own.

---

## 6. Tests every project writes

- A control is hidden without its capability, and shown with it.
- A 403 refusal renders `detail` verbatim, and the dialog stays open.
- A plain "not permitted" names the missing capability.
- A 404 renders "not found" with nothing more.
- After a successful write, `ENTITLEMENTS_KEY` is invalidated.
- The restriction form sends a single `row_predicate` (`in` as a list, null
  operators with `value: null`).
- An admin route redirects an unentitled user (`RequireCapability`).
- `jest-axe` passes on each screen.

Then run `make audit`: Task 10 checks F1–F6 on your screens. Tick the checklist in
`FRONTEND-CONFORMANCE.md` §4 (C1–C8) in the PR.

Mock `lib/api.ts` (or `fetch`), never the hooks — see `frontend/tests/entitlements.test.tsx`
for the pattern.
