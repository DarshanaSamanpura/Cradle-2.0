# Workflow: Build the virtual employee screens

Use this in a **per-user** Cradle project when the BRD models an organization
chart with agent seats. Read `docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md` first — it
holds the rules this playbook keeps pointing back to — and
`docs/guides/FRONTEND-CONFORMANCE.md` (the rules F1–F11 `make audit` checks), and
open `docs/guides/virtual-employees-frontend/reference-prototype.html` in a browser.

---

## Step 1 — Decide the screens from the BRD (no code)

> "Read `AGENT.md` §3, §5, §10 and §12 and `VIRTUAL-EMPLOYEES-FRONTEND.md` §3. List
> the screens this project needs, which are read-only, and the BRD's words for each
> position, agent and metric. Flag anything the BRD leaves unanswered as a §14
> question."

The seat chooser and the inbox are almost always in; the chart, agent seats and
setup by conversation when managers configure agents in the product; spend and the
process views only if the BRD asks managers to watch the work. Ask in §14: who
appoints and changes positions, how long items wait before going up, budgets, which
outside actions may skip asking, and whether a setup assistant model will be
installed. Confirm `AGENT.md §8 → Frontend design` is 🟢 (`frontend/CLAUDE.md`).

---

## Step 2 — Map every control to its capability

> "For each screen and control, write the endpoint it calls and the capability it
> requires (`VIRTUAL-EMPLOYEES-FRONTEND.md` §4). This table is what `useCan` and
> `RequireCapability` will use."

No role names (F4). Appointing needs `authz_principal:list` on the manager's seat
for the people search — add it to the groups plan.

---

## Step 3 — Data layer

> "Write each page's `api.ts` and `hooks.ts` with the types from `src/types/org.ts`,
> `inbox.ts` and `process.ts`; requests through `apiRequest` (F1); query keys under
> `["org", …]`, `["inbox", …]`, `["process", …]` ending in the token. Use
> `lib/inbox.ts` for the inbox (F8) and `lib/setup.ts` for the setup assistant (F9)
> instead of writing those calls. Delegations and appointments are
> `useAccessMutation`s (F6)."

Check: no hand-written response types, no cache patching, no request to
`/decision`, `/messages` or `/conversation` outside the shared hooks.

---

## Step 4 — The shared pieces in every screen

> "Every failure shows as `<Refusal error={…} />` (F3); every limit or filter as
> `<RuleText sentence={…} expression={…} />` (F10); every case reference as
> `<CaseRef caseRef={…} />` (F11); every agent with the agent icon (C9)."

---

## Step 5 — Screens, in order

Seat switcher → Inbox → Inbox item → Org chart → My agents → Setup by conversation
→ Talking to an agent → Agent seat (detailed) → (Spend → Process map → Case view → Bottlenecks). Build
from `components/ui/`; follow the reference prototype for layout and wording, and
`VIRTUAL-EMPLOYEES-FRONTEND.md` §4 for what each shows.

Redirect if it tries to:
- work out in advance whether a move, appointment or delegation will be allowed →
  "Offer it and let the server refuse (rule 1)."
- approve "the latest" version rather than the one on screen → "Send the version
  rendered; announce a revision (rule 3, F8)."
- pre-fill the reply box with approving words, or send the agent's text as the
  person's → "Only the person's own words (rule 4)."
- show a condition or filter expression on its own → "Its sentence first (F10)."
- apply a setup proposal as soon as the assistant returns it → "A card the person
  confirms, applied only on their final click (rule 7, F9)."
- draw the chart as an indented list only → "A top-down chart, with the list as the
  text view (§4)."

---

## Step 6 — Wire the routes

> "Register the routes in `App.tsx` only in per-user mode, inside `RequireAuth` and
> `SeatGate` (F7), each wrapped in `RequireCapability` with its list capability
> (F5). Show each navigation entry only when `useCan` holds for it."

---

## Step 7 — Static analysis, then tests, then the audit

`tsc --noEmit` → `eslint` (`frontend/CLAUDE.md` → Static analysis), then the test
list in `VIRTUAL-EMPLOYEES-FRONTEND.md` §6, then `make audit` — Task 10 must report
nothing for your screens. A failure names the rule; fix it as
`FRONTEND-CONFORMANCE.md` says rather than opting out.

---

## Step 8 — Try it for real

With `make dev` in per-user mode: appoint one person to two positions and sign in
as them (the chooser, then switching); as a manager, delegate something the seat
above does not hold, move an agent seat and read what it would lose; have an agent
raise an item, revise it, and approve the old version (the 409). Each must show the
server's own words. Then tick C1–C5 and C9–C15 of the checklist
(`FRONTEND-CONFORMANCE.md` §4) in the PR.
