# EVENT-DRIVEN-WORK.md — how work moves between seats

> **Reading this file.** Read the section you need, found by its heading (`## 7.`).
>
> | To work on | Read |
> |---|---|
> | The shape, in short | §1 |
> | Who may hear an event · declared subscriptions | §2 · §3 |
> | The case journal | §4 |
> | The seat runtime and claims | §5 · §6 |
> | Piles, sweeps and stuck cases | §7 · §8 |
> | The process map, case view and bottlenecks | §9 |
> | Scheduled work | §12 |
> | Notifications and other reactions (agents' work, never a module) | §13 |

> **Status: decided and built, 2026-10-04.** Written for Major Task 5 of the
> virtual employees phase. It makes buildable what `VIRTUAL-EMPLOYEES.md` §5a and
> `CRADLE-DECISIONS.md` #24 decided — events wake, records decide — with two additions
> the developer asked for (subscription filters, related cases). The developer
> agreed every answer in §11, Q1 with a refinement (`CRADLE-DECISIONS.md` #32).

**As built (2026-10-04) — commit 1 of 3, the journal and who may hear what.**
`agent/events/delivery.py`'s `hears`: the emitting capability, or a `read`-class
capability on the same resource for `succeeded` events only, at subscribe time
and on every delivery. `case_journal` (migration `0008`; ids stored as text, as
in `audit_log`, so bookkeeping can never be what fails an action), written by
`@requires` through `agent/authz/journal.py` inside the action's unit of work —
opened or joined for every successful non-read call on a declared entity
wherever there is a database. `related={resource: param}` on `@requires`,
recorded in `registry.json`. An inbox approval's entry carries the item and,
for a message approval, the message.

**As built — commit 2 of 3, subscriptions and the runtime.** `seat_subscriptions`
and `work_claims` (migration `0009`); `org_agent:subscribe` / `unsubscribe` at
`/api/org/agents/{id}/subscriptions`, refused unless the event is catalogued and
the seat can hear it, filters validated as CEL over `event` and `body`.
`agent/seats/`: the runtime holds **one trusted system subscription per
process** (with Redis, one consumer group, so each event is routed by one pod)
and, per subscribed seat, runs the same delivery gate with the seat's agent as
owner, the self-event guard and the filter, then queues a `Wake`. Workers
(`SEAT_WORKERS`) claim, run the installed `SeatHandler` in the event's
correlation — one trace from the first event to the last action — and release.
Subscriptions are re-read every `SEAT_SUBSCRIPTION_REFRESH_SECONDS` (5) per
process. Done: §8's invoice filed by AP Intake is matched and added to a payment
run on events alone; a filter routes invoices over 10,000 to Senior Matching.

**As built — commit 3 of 3, piles, sweeps and stuck states.** `@pile`
(`agent/seats/piles.py`, named `<resource>:<state>`, given the seat's principal so
it can keep to the seat's rows); a subscription names its pile and may set
`stuck_after_hours`. The `sweeps` job (`agent/seats/sweep.py`) runs each pile in
its own bounded transaction (`SEAT_SWEEP_BATCH`, 100) and queues wake-ups through
the same queue, workers and claims as events — skipping cases the seat finished
within `SEAT_SWEEP_BACKOFF_MINUTES` (60), so a case parked waiting for its owner
does not cost a model call every tick; a claim is therefore expired and stamped
when a run ends, no longer deleted (migration `0010`). A case waiting longer than
its subscription allows raises one `stuck` item per episode. Tested: the flow
completes with every other event dropped, and with every event delivered twice.
Also: an event body over 64 KB is published as a marker, not the data
(`events/emission.py`), since buses bound how many events they hold, not how
big they are.

**In one paragraph.** A person who manages an agent seat declares which
business events it works on, optionally only some of them ("invoices over
10,000"). When a capability succeeds, `@requires` already publishes an event;
the bus delivers it to every seat subscribed to it that may see that record. A
delivery is only a wake-up call: it puts "AP Matching, look at invoice 4471" on
a queue, and a worker — never the bus, never the job runner's tick, never inside
a transaction — claims the work, runs the agent, and releases it. The agent
reads the record by id through its own capabilities and acts through the same
gate as always. Every action on a case is written to a **case journal** in the
same transaction as the action, and that journal is what the workflow views of
Task 6 are drawn from. Sweeps catch what events miss; cases stuck too long in
one state raise inbox items.

---

## 1. The shape 🟢 (#24)

```
AP Intake files 4471 ─► invoice:ingest commits + journal entry
        │ after commit
        ▼
invoice.ingest.succeeded ─► bus: AP Matching subscribed? filter matches? may it see 4471?
        │ yes
        ▼
seat runtime queue: wake(AP Matching, invoice:4471)            ← fast, nothing slow here
        │
        ▼ worker thread, no transaction open
claim(AP Matching, invoice:4471) — someone else has it? stop
        │ won
        ▼
run the agent: reads invoice 4471 (invoice:read), decides, acts through the gate
        ├─ invoice:match → journal entry + invoice.match.succeeded → AP Payment Preparation
        └─ beyond its limits / not its job → inbox item for the AP Accountant
        │
release the claim
```

**Agents never emit events.** Events come only from capabilities, through
`@requires`, on success and failure. So what can follow what is known from the
code (which events a capability emits) and the configuration (which seats
subscribe to them), and an agent can only ever cause the outcomes of
capabilities it was delegated. That is what makes the workflow drawable (§9),
and what stops a manipulated agent waking arbitrary seats.

**An event is never an instruction and never the truth.** The agent takes the
entity id from it and reads the record through its own capability at the moment
it acts. Events can be lost (the bus publishes after commit, with an accepted
crash window), duplicated (redelivery), and reordered; the record's state, the
claim, and sweeps make all three harmless.

## 2. Who may hear an event 🟢 (#32)

**Today** (`AUTHORIZATION.md` §7): a subscriber must hold the capability that
*emitted* the event. That was right for people watching their own kind of
work, and is wrong for seats: AP Matching would need `invoice:ingest` to hear
that an invoice was filed — and could then file invoices itself, which is
exactly the separation the seats exist to keep.

**Decided (#32):** hearing that something happened to a record is reading it. A
subscriber may hear an event if it holds the capability that emitted it **or
any `read`-class capability on the same resource** (`invoice:read` for
`invoice.ingest.succeeded`) — and in the second case **only `succeeded`
events**: a failed attempt is history about people, not data about the record,
so failures stay with holders of the emitting capability and the audit log. Delivery still shapes the body per subscriber —
hidden columns stripped, rows outside its filter dropped — exactly as today, so
nobody hears more than they could read. The risk class comes from the
registry, which `make audit` already floors against the code, so a capability
cannot be labelled `read` to widen who hears what. The resource must match
exactly — `invoice:read` hears `invoice.*`, never `invoice_line.*`. This changes
a framework rule for people as well as agents (`AUTHORIZATION.md` §7).

## 3. Declared subscriptions 🟢 (#24, #32)

```sql
seat_subscriptions (
  id, seat_id,            -- an agent seat
  event_key,              -- e.g. invoice.ingest.succeeded — must exist in the catalog
  filter,                 -- optional CEL over the event (below)
  filter_description,     -- the sentence the manager approved, required with a filter
  pile,                   -- optional: the named pile this seat sweeps (§7)
  stuck_after_hours,      -- optional: how long a case may sit in that pile (§8)
  declared_by, created_at, retired_at
)
```

- **Declared by whoever manages the seat** (`org_agent:subscribe`,
  `org_agent:unsubscribe`), never by the agent; checked against §2's rule when
  declared; recorded like a delegation; shown on the seat page, which also lists
  what the seat could subscribe to now (`subscribable`) and the declared piles,
  so a form never has to learn the rule from refusals.
- **Registered on the bus** as one `Subscription` per seat, owned by the seat's
  agent principal, at startup and whenever the declarations change — so every
  delivery is authorized per event by the bus, as today.
- **A filter** is a CEL expression over the subscriber's own copy of the event,
  after delivery has shaped it: `event` (capability, outcome, entity id, actor
  kind) and `body` (the capability's result, as this seat may see it). For
  example `body.total > 10000` routes large invoices to Senior Matching. Same
  engine, sandbox and write-time validation as limits; an expression that fails
  to evaluate does not wake the seat, and is logged. The map shows each filter
  as a labelled branch, in its approved sentence.
- **A seat ignores events caused by its own agent.** Multi-step work within one
  seat is the agent's own plan, not a chain of events — and this is the guard
  against a seat waking itself in a loop.

## 4. The case journal 🟢 (#24, #32)

```sql
case_journal (
  id, tenant_id,
  case_ref,               -- 'invoice:4471' — the resource and the entity id
  related,                -- other cases this action touched: ['payment_run:R-12']
  capability, seat_id, actor_id, actor_kind,
  item_id,                -- the inbox item, when the action was an approval
  approval_message,       -- and the person's approving message, if by message
  correlation_id, at
)
```

- **A case is any record a capability acts on** — there is no cases table.
  `case_ref` is the capability's resource and the entity id it already declares
  with `entity=` or `entity_from_result=`.
- **Written by `@requires`, inside the action's transaction**, for every
  successful call of a capability that is not `read`-class and declares an
  entity. If the action committed, its entry exists; if it rolled back, neither
  does. Refusals and failures are not journal entries — they are in the audit
  log, and the case view reads both.
- **Related cases** are declared on the capability:
  `@requires("payment_run:add_invoice", entity="run_id", related={"invoice": "invoice_ids"})`
  — the parameter may hold one id or a list. The entry then appears in each
  invoice's history too, so invoice 4471's view continues into "added to run
  R-12" and "R-12 released on Friday".
- **Read like data**, through capabilities: a person sees journal entries only
  for records their seat may read (Task 6).

## 5. The seat runtime 🟢

- **Wake-ups are queued, never run on the bus.** A delivery puts
  `wake(seat, event key, case_ref, correlation id)` on a bounded in-process
  queue and returns at once, so the bus never waits on a model. A full queue
  drops the wake-up and logs it; the sweep picks the work up later (§7).
- **Workers run agents.** `SEAT_WORKERS` threads per pod (default 4) take
  wake-ups from the queue. For each: claim (§6) → build the agent's principal
  through the tool adapter → call the seat's handler → release the claim. No
  transaction is open while the agent runs; every action it takes opens its own,
  through the gate.
- **The handler is a seam.** `SeatHandler.handle(context)` receives the seat,
  the wake-up and an adapter bound to the agent, and acts through tool calls.
  The template has no LLM wired, so tests use a scripted handler; a project
  plugs in its SDK agent with the seat's own HippoDb fabric (created on first
  run, as decided in Task 2), with the timeouts `SDK-LINKAGE.md` requires.
- **Budgets bound everything.** A seat at its budget is refused by the gate on
  its first call, raises its one budget item, and stops — so a cascade cannot
  spend without limit. Its model tokens are budgeted too (`tokens`, #90).
- **One agent cannot flood the bus** (#93, `agent/authz/event_rate.py`). Every
  capability call emits an event, so the gate counts each agent seat's calls that
  are not reads over a rolling minute and refuses the next one past
  `AGENT_EVENTS_PER_MINUTE` (60; 0 for none) before it runs — nothing is emitted —
  with one `budget` item an hour to its owner. In the `AGENT_EVENTS_BREAKER`-th
  (3) separate minute within an hour that the seat is refused, Cradle stops it with
  its own stop switch (#92, `stopped_by` null, a reason saying why) and its owner
  is told; a person resumes it. Counted per process: several processes each allow
  their own minute.

## 6. Claims 🟢

```sql
work_claims (seat_id, case_ref, claimed_by, claimed_at, expires_at,
             PRIMARY KEY (seat_id, case_ref))
```

- **One claim per seat and case.** Claiming is one statement: insert, or take
  over a claim whose lease has expired — and only one claimant wins. A
  duplicate event, a second replica, or a sweep racing a delivery all find the
  claim taken and stop.
- **Leases expire** (default 15 minutes; a long run renews), so work held by a
  pod that died is free again rather than stuck forever.
- **Released when the run ends**, whatever its outcome. The agent's next
  wake-up for the same case — a new event, the next sweep — starts fresh from
  the record.
- **Generic, not on the business record.** Cradle has no business tables, so the
  claim cannot be a status change on the invoice. A project can still use its
  own status as well; the claim is what Cradle guarantees.
- **Actions must be safe to repeat.** A claim prevents two runs at once; it
  cannot undo an email sent just before a crash. Capabilities with outside
  effects should refuse an exact repeat for the same case — documented as a
  rule for project capabilities, as `@requires` cannot know what "the same" is.

## 7. Piles and sweeps 🟢

A **pile** is the set of records in the state a seat works on — "filed,
unmatched invoices". Cradle cannot know what that means for a project's
tables, so a project declares it, like a fact:

```python
@pile("invoice:unmatched")
def unmatched(conn) -> Iterable[tuple[str, datetime]]:
    ...  # read-only: (entity id, in this state since)
```

"Since" may be a moment with a zone, a time without one (the organization's
wall-clock time, `BUSINESS_TIMEZONE`) or a date (the start of that day there);
the sweep, stuck items and bottlenecks read all three alike
(`agent/business_time.py` `as_instant`, `CRADLE-DECISIONS.md` #74).

A subscription names its pile. The **sweep** — a job on the existing job
runner — lists each subscribed seat's pile and queues a wake-up for every entry
the seat is not already working on. That turns a lost event into a short
delay. Sweeps go through the same queue, workers and claims as events, so a
case reached both ways runs once.

**A case handed to someone else is left alone** (2026-10-10, `CRADLE-DECISIONS.md`
#69; the pilot's F30). A case can stay in its pile for a good reason: the seat did
its part and is now waiting on someone, and the record will not change until they
act. Waking the seat every tick would only raise the same request again — an
approval for a reworded email, the same question — and bury the person's real
work. So each claim records whether its case is **waiting**, and the sweep skips
it while it is:

- **On a person** — set by Cradle, never by the model: when a run ends having left
  an open inbox item its seat raised (during the run, or on that case), the claim
  waits on that item. When the item is decided, the wait is over. The sweep also
  checks the item is still open, so a missed clear can never strand a case. A case
  waiting on a person raises no `stuck` item either: the person's item is already
  in front of them and moves up the chart on its own deadline.
- **On someone outside** — a supplier the agent emailed, a customer who will call
  back. The agent says so with the platform tool `wait_for_outside_reply`
  (`seat_work:wait`, held by every agent) for the case it is working on, with a
  limit of 1 to 720 hours. After that the case is swept again as usual.

Both kinds of waiting are listed to the agent on every turn, with its schedules,
under "What you are waiting on" (`CRADLE-DECISIONS.md` #87).

**A case that keeps producing nothing backs off** (`CRADLE-DECISIONS.md` #91). A
case can sit in its pile with nothing the agent can do and nobody to wait on — the
part not yet in stock, the customer who has not paid. Each sweep run on it that
ends having written nothing (no capability call that is not a read; the run's
record, #89) is counted in its claim's `quiet_runs`, and the sweep leaves it alone
`SEAT_SWEEP_BACKOFF_MINUTES × 2^quiet_runs`, at most `SEAT_SWEEP_BACKOFF_MAX_HOURS`
(24): after 1, 2, 4, 8 … hours, then daily. A run that writes anything, or an event
about the case — something changed — starts the count over; a scheduled run leaves
it. The `stuck` alarm is not affected: back-off quiets the agent, never the owner's
warning.

A new event on the case still wakes the seat — something changed — and a new
claim clears any wait: the run starts over. `ask_owner` called in a run without a
`case_ref` is tied to the case the run was woken for. The case view
(`GET /api/process/cases/{case}`) lists waiting seats in `working_now`, with
`waiting` (`person` or `outside`), the item or the time, and the reason.

## 8. Stuck states 🟢

A subscription may also say how long a case may sit in its pile —
`stuck_after_hours`. The sweep raises one inbox item, kind **`stuck`**, for the
seat's owner when an entry has been in the pile longer than that ("invoice 4471
filed but unmatched for 2 days"), deduplicated per seat and case. It is a
small, early piece of the watch-and-alert pattern: stalled work complains.

## 9. The views drawn from it 🟢 (§5a, #33)

Three read-only views, in `agent/services/process/`, served at `/api/process/*`.
Each covers **the caller's part of the chart**: their seat and everything beneath
it — for a person holding no seat, their implicit seat's agents, or with none
(the bootstrap administrator) the whole tenant.

- **The process map** (`GET /api/process/map`, `org_process:read_map`) — nodes
  are seats, with their type and whether they are vacant. Edges, all generated:
  `event` from each seat holding a capability to each seat subscribed to its
  event, labelled with the filter's approved sentence (from `outside` when no seat
  in view can cause it); `escalation` from each agent seat to the seat above;
  `limit` for each delegation with a condition; `confirm` for each delegated
  capability a person must confirm. Change a subscription and the map changes —
  there is nothing else to edit.
- **The case view** (`GET /api/process/cases/{resource}:{id}`,
  `org_process:read_case`) — the case's journal entries, including those where it
  is a related case; its refusals from the audit log; its inbox items, open and
  decided, with deadlines and an overdue flag; the seats holding a live claim on
  it; and where it is — the last step and whose inbox it waits in. Refusals
  carry the case they were about: `@requires(entity=...)` stamps it on the
  inbox item.
- **The bottleneck view** (`GET /api/process/bottlenecks`,
  `org_process:read_bottlenecks`) — per subscribed pile: how many cases wait
  (counted to 100, then "more"), how many are stuck past the subscription's
  deadline, and the oldest; per seat, open inbox items by kind and how many are
  overdue. Each pile runs as its seat, as the sweep runs it, in a savepoint — a
  failing pile blanks only its own row.

**A case is read like its record.** The view needs a `read`-class capability on
the case's resource. If the caller's permissions filter that resource's rows,
the record must pass the filter, and the view can only check that through a
loader the project declares with `@case_record("invoice")`
(`agent/authz/records.py`): a read-only function of the connection and the id,
returning the record or `None`. Without a loader a row-filtered caller is
refused — a case is never shown by default. Any case in the history — the case
itself or a related one — whose resource the caller cannot read shows as
`payment_run:(not visible to you)`, never its id. Anything refused reads as not
found.

The screens are the frontend phase's; these are their data.

## 10. Building it 🟢

Three commits:

1. **The journal and who may hear what:** `case_journal` with related cases,
   written by `@requires`; the `related=` declaration in the registry; §2's
   subscription rule, if agreed.
2. **Subscriptions and the runtime:** `seat_subscriptions` with filters,
   registration on the bus, the queue, workers, `work_claims`, the `SeatHandler`
   seam with a scripted handler, the self-event guard. Done when the §8 invoice
   in `VIRTUAL-EMPLOYEES.md` runs through the four fixture seats on events
   alone.
3. **Piles, sweeps and stuck states:** `@pile`, the sweep job, `stuck` items —
   and the same flow still completing when every other event is dropped or
   delivered twice.

## 11. Questions, answered 🟢

All eight answered on 2026-10-04 (`CRADLE-DECISIONS.md` #32): Q1 as proposed, with read-only subscribers hearing only `succeeded` events; Q2–Q8 as recommended.

- **Q1. Who may hear an event.** Add "or any `read`-class capability on the same
  resource" to the subscription rule, for people and agents alike (§2).
  Recommended: yes — without it, seats cannot hear each other without being
  given each other's capabilities.
- **Q2. Piles declared in project code** (`@pile`), like facts. Recommended: yes.
- **Q3. Generic claims** in a `work_claims` table, 15-minute leases. Recommended: yes.
- **Q4. Workers and the queue.** 4 workers per pod by default; a full queue drops
  the wake-up and relies on the sweep. Recommended: yes.
- **Q5. What the journal records.** Successful, non-`read` calls on a declared
  entity; refusals stay in the audit log. Recommended: yes — journalling reads
  would bury the history in lookups.
- **Q6. A `stuck` inbox kind.** Recommended: yes.
- **Q7. A filter that fails to evaluate does not wake the seat** (logged), and
  stuck-state deadlines catch anything that never arrives. Recommended: yes —
  waking a seat on a broken filter could route work to the wrong branch.
- **Q8. The SDK handler.** The template ships the seam, the scripted handler and
  documented reference wiring, not a live model in CI. Recommended: yes.

## 12. Scheduled work 🟢 (#55, #56)

Events wake a seat when something happens; a **schedule** wakes it when the time
comes — "every Monday at 08:00, email me how Colombo did last week", "on the 1st,
send statements to every customer with an open balance", "remind me at 16:00 to
call about job 2231". Records that sit in a state too long stay the sweep's job
(§7); a schedule is for work that is due by the clock.

**What a schedule is.** It belongs to an **agent seat** — a person's own agent or
one they manage; a person's own seat never runs anything. It holds an instruction
in plain words and either an RFC 5545 rule (`FREQ=WEEKLY;BYDAY=MO;BYHOUR=8`) or one
moment, read in an IANA time zone, so 08:00 stays 08:00 across a daylight-saving
change. Rules may use `FREQ` (hourly to yearly), `INTERVAL`, `BYDAY` (including
`1MO`, `-1FR`), `BYMONTHDAY`, `BYMONTH`, `BYHOUR`, `BYMINUTE`, `COUNT`, `UNTIL`
and `WKST` — what cannot hang the recurrence library on a rule that never occurs
(`agent/seats/recurrence.py`). Every schedule answers with its **next three runs**:
show those to the person, not only the rule.

**Who manages schedules.** `org_schedule:create`, `list`, `update`, `delete`
(`/api/org/agents/{seat_id}/schedules`, `services/org_schedules/`):

- **Every agent, for its own seat** — inherited, like asking its owner
  (`AGENT_SCHEDULING` in `agent/authz/decisions.py`). In chat it uses the platform
  tools `schedule_my_work`, `list_my_schedules`, `change_my_schedule`,
  `delete_my_schedule` (`agent/toolkits/schedules.py`), always on; the seat is
  never a parameter.
- **A person, for the agent seats they manage**, through their groups
  (`make authz-grant` gives the first administrator `org_schedule:*` with `org_*`).
- `AGENT_SCHEDULING=false` takes it from every agent — the tools go too; a
  manager can still delegate it to one agent. People's endpoints are unchanged.

Guards, since nobody approves an agent's schedule up front: its own seat only; no
recurrence more often than `SCHEDULE_MIN_INTERVAL_MINUTES` (15); at most
`SCHEDULE_MAX_PER_SEAT` (25) live schedules a seat; a schedule in no time zone is
read in `SCHEDULE_DEFAULT_TIMEZONE`, else `BUSINESS_TIMEZONE` (UTC); every schedule visible to, changeable
and deletable by the agent's person or manager. Deleting marks the row; the
history still names it.

**When it runs** (`agent/seats/schedules.py`). A job on the job runner takes due
schedules of live, held agent seats with `FOR UPDATE SKIP LOCKED` — several
backends never take the same one — moves each to its next run, commits, then
queues a wake-up on the seat runtime (§5): the same queue, workers and claims as
events. The case is `org_schedule:<id>`, so a run still going when the next
occurrence comes due holds the claim and that occurrence is skipped. Missed runs
fire **once**; a one-off is spent after it fires; a seat with no holder keeps its
due schedule until someone holds it again; a retired seat's never fire; a full
wake-up queue drops that run and the next occurrence still comes.

**What the agent gets.** The reference seat handler opens the turn with the
instruction and when it was due, read by the runtime — never by the model — and
does nothing for a schedule deleted before its run. The run acts with the seat's
authority **at that moment**: a schedule grants nothing, and a capability revoked
after it was created is refused.

**Approvals.** Each `external` or `irreversible` call a run makes is its own inbox
item, like any agent call (`INBOX.md`). An `external` capability declared
`preauthorizable=False` always asks, whatever a manager pre-authorizes (#54).

**Application scope** (decided 2026-10-08):

- **One approval for a whole run** — "send these 300 statements". Give the project
  a capability that takes the batch — `statement_run:propose(customer_ids)`,
  `risk="external"` — and have its seat handler, or the agent, call that once
  instead of the per-customer send; the person approves one item, and the
  capability sends each.
- **A `schedule` kind in the project's setup assistant.** The reference assistant
  proposes changes to a seat's delegations, limits and subscriptions; a project
  that wants schedules there adds a proposal kind applied through the endpoints
  above, like the others.
- **Cron expressions, calendars, misfire policies.** Not offered: rules and
  one-off times cover the products seen so far (#55).

## 13. Reactions are agents' work — notifications included 🟢 (#60)

When something should happen *because* something else did — tell the customer
their estimate is approved, chase an unpaid invoice, remind a mechanic — that is
**work for an agent seat**, not plumbing. A Cradle project does not grow an
enterprise-style notification module, a plain-code event subscriber, an outbox
worker or a project job for it. The pieces already exist:

| What the reaction needs | Where it lives |
|---|---|
| To start when a business event happens | The seat's subscription (§3), with a filter where only some cases matter |
| To do the outside thing — email, SMS, a supplier's portal | The project's own capability, `risk="external"`; pre-authorized by the seat's manager, or `preauthorizable=False` where every send must ask a person (`CRADLE-DECISIONS.md` #54) |
| Never to be lost, and to retry | A pile (§7) of the records still waiting for it, with `stuck_after_hours`: the sweep re-wakes the seat, and a `stuck` item goes to its supervisor |
| To happen at a time | The seat's schedules (§12) |
| One sender many seats use | One agent seat others hand work to through the records, never directly (#17) |

The capability refuses an exact repeat for the same case, so a retry after a
crash never sends twice (`docs/guides/BACKEND-RECIPES.md` → "Running agents on events").

What this buys: the reaction is supervised, limited, budgeted and audited like any
agent's work, changes with the chart instead of with code, and can use judgement
("this customer prefers SMS"). What it costs: each reaction is an agent run. That
is the design, decided 2026-10-09 — a project that finds a reaction too costly to
run as an agent raises it as a 🔴 rather than adding a plain job.

Cradle's own housekeeping — inbox escalation, budget warnings, sweeps, firing
schedules, audit retention — stays in the job runner: it is the platform's, not
the business's.

### Where an agent sits — three layers (#61)

Decide where a piece of work belongs before giving it to an agent:

1. **Mechanics, in code.** Deterministic work with nothing to judge — the delivery
   adapter behind an `external` capability (SMTP, SMS), message templates, de-
   duplication, rate limits (or the ledger and limits Cradle already has). No
   model call; it lives inside the capability.
2. **System agents, under whoever runs the system** — work about the system
   itself: a stuck-work watcher, an access reviewer (groups no longer used, idle
   agent seats), data-quality checks, inbox summaries. They mostly read
   (`org_process:read_*`, `authz_*:list`, `inbox:list`), delegated from that
   person's seat and scoped to their tenant; their approvals reach the person who
   answers for the system.
3. **Business agents, under the business owner of the work** — anything that
   decides, or speaks to customers and suppliers, notifications included. Never
   under a system administrator: the approvals would reach someone with no
   business context, and the agent would need data across every boundary the
   business draws.

Cradle ships one layer-2 agent and no layer-3 ones: the Screen Assistant, beneath
every company's System Administrator (`CRADLE-DECISIONS.md` #98, #99). Which others a
product has, and who supervises them, is the project's design, proposed in its
interview (§3 → Organization and agents).

An agent seat records its layer — `layer`: `business` (the default) or `system` —
set when it is created (`POST /api/org/agents`, an org template's `"layer"`) and
changed by its manager (`PUT /api/org/agents/{seat_id}/layer`,
`org_agent:set_layer`). It is returned by the chart, the agent-seat reads and the
process map so screens can tell the two apart (#62). It is a **label**: nothing
checks where a system agent sits or what it holds.
