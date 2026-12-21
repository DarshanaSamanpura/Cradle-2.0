# BRD-AUTHORIZATION-QUESTIONS.md — What the BRD must answer for authorization and agents

**For:** the maintainers of **Luthen Analyst**, the client-facing BA agent whose
`AGENT.md` becomes a Cradle project's BRD — and for anyone running Cradle's own
fallback interview, which asks the same questions.

Cradle projects ship with an authorization framework: roles, per-field and
per-record visibility, an audit trail, and limits on what an AI agent may do on
its own (`docs/reference/AUTHORIZATION.md`). They also ship virtual employees:
AI agents that hold positions on the client's org chart, do a defined job, and
ask a person before anything irreversible (`docs/reference/VIRTUAL-EMPLOYEES.md`).
Both are configured from the client's BRD, so these questions need answering
during the BA interview. When they are missing, they come back to the client
later as open questions (🔴 in `AGENT.md` §14) and hold up development, because
the developer is told not to guess them.

## The questions — access

1. **Roles.** What kinds of user are there (for example accountant, manager,
   auditor), and what may each *do* in the product?
2. **Hidden fields.** Are some fields hidden from some roles? (for example
   salaries, personal contact details, margins)
3. **Hidden records.** Do some roles see only some records? (for example only
   their own region, team, customers or cases)
4. **Separate organisations.** Does the product serve several client
   organisations whose data must never mix? If so: who is each one's first
   administrator, how will a person prove their email address before joining the
   organisation that invited them (an emailed link, a code, the client's single
   sign-on), and does anyone outside them — the vendor's support staff —
   need to see their data? (They would get an account inside each organisation
   that agrees to it, never one that sees across them.)
5. **Audit trail.** Whose actions must be traceable, and **for how many days**
   must that record be kept? Are there records where even *viewing* them must be
   recorded? (Cradle keeps everything until told otherwise; the client decides.)
6. **Ask-first and never-do.** Which actions must an AI agent never take on its
   own? By default every action that cannot be undone or that reaches outside
   the organisation (moving money, sending email, deleting records) is
   **prepared by the agent and approved by a person** before it happens. Is
   there anything a person must never be able to approve either — an action
   nobody may take through the product at all? And is anything safe enough for
   an agent to do without asking?

## The questions — organization and agents

7. **The organization.** Which positions does the product serve, and who
   reports to whom? A rough chart is enough; a pilot needs a handful of
   positions, not the whole firm. (Cradle has starting charts for adult care,
   catering and events, accounting firms, hospitals, airport ground
   operations, warehousing, retail chains, hotels, manufacturing and property
   management.)
8. **Which work could an agent do?** For each candidate: what is the job, in
   one sentence; what starts the work (for example "a document arrives", "an
   invoice is approved" — or a time: "every Monday at 08:00, Colombo time");
   who may set up or change such schedules; and which person supervises it. Good candidates are
   repetitive, rule-bound and have clear inputs; a position that carries final
   accountability stays with a person.
9. **Limits and budget.** For each agent: what may it do up to what amount or
   how often (for example "invoices up to 500", "no more than 20 emails a
   day"), and what may it spend in model calls per day or month?
10. **Who changes things later?** Once live, who may change the chart, add or
    change agents, and raise their limits or budgets — and up to what ceiling?
    How long may an approval wait before it goes to the supervisor's manager?

## Where the answers go in `AGENT.md`

| Question | Section |
|---|---|
| 1 Roles | §3 Primary user, and §10 → Roles and groups |
| 2–4 Hidden fields, hidden records, separate organisations | §10 → Access & visibility, §10 → Roles and groups |
| 5 Audit trail | §10 → Audit logging, §10 → Audit retention |
| 6 Ask-first and never-do | §10 → Hard gates; per-agent exceptions in §3 → Organization and agents |
| 7 The organization | §3 → Organization and agents, "Starting chart" |
| 8–9 Agents, limits, budget | §3 → Organization and agents, "Agent seats" |
| 10 Who changes things later | §10 → Change policy |

The headings already exist in Cradle's template (`docs/templates/agent-md-template.md`),
so an `AGENT.md` that uses them needs no reshaping. Keep the section numbers:
Luthen HQ decides which sections a client sees by number.

## What Cradle does with them

For the developer's side — how each answer becomes groups, restrictions,
tenancy, audit retention, risk classes, the project's org chart and its agent
seats — see `docs/protocols/DEVELOPMENT-PLAN.md` → "From BRD to authorization". Cradle's own interview
proposes the chart and agents from the answers above when a BRD arrives
without them (`docs/protocols/BRD-INTERVIEW.md` → "Organization and agents — propose, don't survey").
