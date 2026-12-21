# Backend recipes

How to build the things a Cradle project adds again and again. `backend/CLAUDE.md` →
"Recipes" says when each applies and keeps the one rule of each that must never be
missed; read the section here before building it. Moved as written from
`backend/CLAUDE.md` (`CRADLE-DECISIONS.md` #119).

## Handlers are top-level functions, not closures — a real gotcha

The original `server.py` defined every route as a closure nested inside `create_app()`
(so each handler could reach `settings`/`handler`/`seed` without re-fetching them). That's
exactly what made `create_app()` fail the mccabe complexity check once it was turned on:
**ruff's `C901` sums a nested function's branches into the enclosing function** — it does not
score each nested `def` independently. A factory with five small route closures reads as one
function with the combined complexity of all five, even though no single route is complex on
its own.

The fix, and the pattern every new `routes/<domain>.py` should follow: route handlers are
**plain top-level functions**, decorated onto a module-level (or mode-selected) `APIRouter`.
Shared per-app resources (`Settings`, the `ChatHandler`, the seed function) are read via
`Depends(...)` from `agent/routes/dependencies.py`, which pulls them off `request.app.state`
— `agent/server.py` sets `app.state.settings` / `.handler` / `.seed_fn` once, at creation.
A route whose *existence* depends on settings (like `/api/register` only existing in per-user
mode) still needs a small selector function, but that function just picks between two
pre-built routers — it doesn't define any routes itself, so it stays trivially low-complexity.

Do **not** revert to a `def create_router(settings, handler): ... @router.get(...) def foo(): ...`
factory shape — it silently reintroduces the same accumulation problem the first time a second
or third route is added to it.

## Worked example — adding a capability

Say `AGENT.md §5` locks a new capability: "summarize the user's week." No existing route
needs the summary shape, and the logic is a dozen lines — so no `services/` file yet:

```python
# agent/schemas/... not needed yet — request/response models live in the route file below

# agent/routes/summary_routes.py
"""GET /api/summary/week — DERIVED FROM AGENT.md §5 (Capabilities)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from agent.fabric import HippoClient
from agent.routes.dependencies import get_settings
from agent.settings import Settings

router = APIRouter()


class WeekSummary(BaseModel):
    highlights: list[str]
    concept_count: int


@router.get("/api/summary/week", response_model=WeekSummary)
def week_summary(settings: Settings = Depends(get_settings)) -> WeekSummary:  # noqa: B008
    client = HippoClient(settings)
    recent = client.load_recent_context(days=7)
    return WeekSummary(highlights=recent.highlights, concept_count=len(recent.concepts))


# Nothing else to wire: startup includes every module-level `router` in agent/routes/
# (agent/discovery.py, CRADLE-DECISIONS.md #67). Never edit agent/server.py for it.
```

Startup refuses two handlers for the same method and path — a clash with one of Cradle's
routes, or a router included twice (a "gathering" router that includes another route
module's router: the scan finds both). And a module in `routes/` or `toolkits/` that fails to
import stops startup rather than being left out. Whatever sits in those folders is live, so
keep unfinished work out of them.

Note `week_summary` is a top-level function decorated directly onto the module-level
`router` — not a closure defined inside a factory. See "Handlers are top-level functions"
above for why that distinction matters once a file has more than one route.

If `week_summary` later grows past ~20 lines, or a `weekly_summary` tool needs the same
logic, extract the body into `agent/services/summary/` and have both the route
and the tool call it.

## Declaring a capability — every option

Beyond the key, `risk` and `entity` (`backend/CLAUDE.md` → "Registering a capability"),
`@requires` takes:

If the audit trail should keep any return-value fields, list them in
`audit_fields=(...)` — the default keeps none, deliberately. If an agent's
limits should be able to count it — a payment total, messages sent — declare
`ledger={"<metric>": "<argument>"}`: every agent call then adds that argument
to the metric's day, week and month totals, readable in a condition as
`week.<metric>`. A number instead of an argument name counts calls:
`ledger={"messages_sent": 1}`. Every agent call already adds 1 to the built-in
`calls` metric — never declare `calls` yourself (`CRADLE-DECISIONS.md` #65).
A condition that needs the database — "a supplier on record" — reads a fact the project declares with `@fact`
(`agent/authz/facts.py`): a read-only function of the connection and the
call's arguments. If an action also touches other records — invoices added to
a payment run — declare `related={"invoice": "invoice_ids"}`, so the case
journal entry shows in each of their histories. Every successful non-read call
on a declared `entity` is journalled automatically, in the action's
transaction. An `external` capability that must always wait for a person when
an agent calls it — whatever a manager would pre-authorize — declares
`preauthorizable=False` (`AUTHORIZATION.md` §5). A capability whose corrections at
approval are about the case, never a lesson — an amount, a quantity — declares
`learns=False`: a person's correction is still kept, never taught to the agent
(`CRADLE-DECISIONS.md` #96).

## Adding an organization chart template

One JSON file in `agent/org_templates/`, named after its `key` — copy
`adult_care.json` for the shape. Every position needs a lowercase key, title, job
description and plain-language responsibilities; human seats may suggest group
names, agent seats must name one of the five work patterns and never have groups
or anything beneath them; there is exactly one root. An agent seat may say
`"layer": "system"` for work about the system itself (the default is
`"business"`, `EVENT-DRIVEN-WORK.md` §13). Never put capability keys in
a template — the project maps suggested groups to its own capabilities. Bump
`version` when changing a template others may have imported from. The test suite
validates every file in the folder.

## Fillable forms

A form the Screen Assistant may fill is declared, in a module of `agent/screens/` that is
not Cradle's (`description`, `fills`, `forms`) — found at startup like a toolkit:

```python
from agent.screens.forms import Form, register_form

register_form(Form(id="estimate_price", title="Price an estimate line",
                   tools=("list_labour", "list_stock"), fields=("labour_hours", "price"),
                   opens_with="estimate:update", never_teach=("price",)))
```

Its `tools` are project tools backed by **read** capabilities, showing only what the
form's users may see; `opens_with` is the capability a person needs to be on the form —
the screen naming it is never enough. Startup refuses anything else
(`CRADLE-DECISIONS.md` #101). The Screen Assistant holds those reads because the form
declares them — grant nothing to it, and nothing extra to the System Administrator. It reads
only for the person asking, intersected with what they may see (#104): keep each read
row- and column-restricted as it is for people (`permissions.filter_for`, `project`), and the
assistant can never show a person more than their own screens would.

When the person saves a form the assistant filled, the save service reports it — inside its
own `@transactional` save, once, as the person saving, with the values it saved:

```python
from agent.screens.submit import record_submit

record_submit(principal, fill_id, {"labour_hours": hours, "price": price})
```

What they changed becomes a lesson, except `never_teach` fields (`CRADLE-DECISIONS.md` #102).
It raises for someone else's fill or a second report, rolling the save back.

## Documents a seat knows

The Screen Assistant's help comes from the project's manual. Name it, and any other
documents a kind of seat should know, in `agent/knowledge.py` — the project's file:

```python
KNOWLEDGE = {"screen_assistant": ["docs/manual"], "garage:ap_clerk": ["docs/supplier-policy.md"]}
```

Cradle indexes each section in the app's PostgreSQL (pgvector) and keeps it current, and
each such seat gets `search_documents` and `read_document` to look things up in them — only
in its own (`CRADLE-DECISIONS.md` #103, #107; `docs/reference/AGENT-RUNTIME.md` →
"Documents a seat knows"). Set `EMBEDDING_MODEL` to search by meaning; without it a seat
reads the contents and opens sections by name. The index is not memory: never write what
an agent learns there, and never load documents into HippoDb. Write each section so it
stands alone, in the language people will ask in. A container that copies only `backend/`
sets `KNOWLEDGE_ROOT`.

## Buddies

Every person on the chart has a buddy, kept by `agent/seats/buddies.py`
(`CRADLE-DECISIONS.md` #114). A service that changes who holds a seat or who is in a
group calls `buddies.reconcile(cur, tenant)` inside its own transaction —
`appoint_holder`, `end_holding`, `retire_position`, `add_member` and `remove_member`
do; a project service that changes holdings or memberships another way does too. A
buddy is chat only: a project service that schedules, subscribes or delegates to a seat
calls `buddies.refuse(cur, seat, "<action>")` beside `screen_assistant.refuse`. Never
build a buddy's principal by hand — `buddies.for_person(agent, person)` gives it the
acting seat's rights.

## Running agents on events

**Reactions are agents' work.** Do not add a plain-code event subscriber, an
outbox worker or a project job to send notifications or react to business events
— an agent seat does it: subscription, an `external` capability, a pile for what
is still waiting (`docs/reference/EVENT-DRIVEN-WORK.md` §13, `CRADLE-DECISIONS.md`
#60). The job runner holds Cradle's own housekeeping only.

Agent seats work on the business events their managers subscribe them to
(`docs/reference/EVENT-DRIVEN-WORK.md`). With an LLM key configured, startup
installs Cradle's reference handler (`agent/runtime/seat_handler.py`,
`docs/reference/AGENT-RUNTIME.md`): each seat's SDK agent, on the seat's own
fabric, model `SEAT_MODEL`. A project replaces it by installing its own with
`agent.seats.runtime.install_handler(handler)` at import, before the app starts —
the reference never replaces one already installed. A handler receives a
`SeatWork` — the seat, the case it was woken for (ids only, never the event body), the agent's principal, and `work.call(tool, **args)`,
which runs through the gate like any tool call. A project script that sets up its
agent seats sets each one's memory instructions beside its job, as the person who
manages it: `agent_seats.set_agent_memory(principal, seat_id, {"remember": …,
"never_remember": …, "link_to": …, "look_first": …})` (`org_agent:set_memory`,
`CRADLE-DECISIONS.md` #106) — drafted from AGENT.md §6 and approved per agent; leave a
seat with none rather than inventing them. Write a seat's job description
as the work, never as its permissions: every turn the agent is told what it may do,
its limits and budget, from the database (`CRADLE-DECISIONS.md` #86), so write each
limit's description as the sentence a person would say ("Purchase orders up to
50,000; a larger one goes to the Storekeeper"). Read the record by its id
first; never trust an event's contents. Call `work.renew()` during long runs to
keep the claim. Capabilities with outside effects must refuse an exact repeat
for the same case: a claim stops two runs at once, not a retry after a crash.

Events can be lost, so every subscription a seat really depends on should name a
**pile**: `@pile("invoice:unmatched")` (`agent/seats/piles.py`) declares a
read-only, bounded query returning `(id, in this state since)` for the records
waiting for that kind of seat; it receives the seat's principal, so keep to its
rows. The sweep job re-wakes seats from their piles and raises a `stuck` item
when a case waits longer than the subscription allows. It leaves alone a case the
seat has handed to someone else — a person, while the item its run left is open,
or someone outside, until the time the agent gave with `wait_for_outside_reply`
(`CRADLE-DECISIONS.md` #69). So a pile can stay "records not yet done": never
filter out cases waiting on a person yourself.

When an agent's work needs something its world may lack — a labour list, a rate,
a supplier's terms — declare the gap topics you expect beside your piles:
`declare_gap("labour_list", "The standard labour list: operations, hours and rates.")`
(`agent/seats/gaps.py`). Agents are told them and report a gap with `report_gap`,
once, to their owner, counted on every repeat (`docs/reference/INBOX.md` §4,
`CRADLE-DECISIONS.md` #88). Read your agents' gap reports: they are requirements.

The case view (`/api/process/cases/invoice:4471`) shows a case only as far as
its record would be shown. For a resource with row filters, declare how to load
one record with `@case_record("invoice")` (`agent/authz/records.py`): a
read-only function of the connection and the id returning the record as a
mapping, or `None`. Without one, a row-filtered person is refused every case on
that resource — safe, but useless to them.

## Verifying invited emails (multi-tenant projects)

A project whose AGENT.md §10 says `**Tenancy:** multi` admits people to a tenant
by invitation, and only once **the project** has verified their email
(`docs/reference/AUTHORIZATION.md` §3, `CRADLE-DECISIONS.md` #53). Cradle sends no mail
and picks no method. Install the check at import:

```python
from agent.authz import tenancy

def _verified(user_id: str, email: str) -> bool:
    ...  # True only once this user proved they control this address

tenancy.install_email_verifier(_verified)
```

When the verification completes (the link is clicked, the code entered), call
`POST /api/me/invitation` for the person — or let their next sign-in do it. Never
join someone to a tenant any other way, and never return `True` without a proof:
an unverified address lets whoever registered it first into the inviting tenant.
`make audit` Task 11 fails a multi-tenant project with no verifier installed.

## Setting up agent seats by conversation

Managers set up and change agent seats by talking to a setup assistant
(`docs/reference/VIRTUAL-EMPLOYEES.md` §4). With an LLM key configured, startup
installs Cradle's reference (`agent/runtime/assistants.py`, model
`SETUP_ASSISTANT_MODEL`); a project replaces it with
`agent.setup_assistant.install(assistant)` at import. An assistant is a callable `(SetupContext, turns) -> Reply`: the context lists what
the seat has and what it could be given (`delegable`, `subscribable`, `piles`);
the reply carries text, suggested replies and at most one proposal, whose kinds and
fields are in `services/agent_seats/_proposals.py` — including `describe`, a new job
description for the seat (`CRADLE-DECISIONS.md` #66), and `memory`, its memory
instructions (#106) — linking only to the kinds `context.anchors` lists, the others named
in `missing`. The context's `pending` holds the
proposals the person accepted in this conversation but has not applied yet: treat
them as done and never propose one again (`CRADLE-DECISIONS.md` #70). Propose only from the context;
anything else is dropped before the client sees it. Never let an assistant call a
capability itself: the person applies each proposal through the seat endpoints.
