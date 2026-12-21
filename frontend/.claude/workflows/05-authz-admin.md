# Workflow: Build the authorization screens

Use this in a **per-user** Cradle project when the BRD calls for access
administration or a "My access" page. Read `docs/guides/AUTHZ-FRONTEND.md` first —
it holds the rules this playbook keeps pointing back to — and
`docs/guides/FRONTEND-CONFORMANCE.md` (the rules F1–F6 `make audit` checks), and
open `docs/guides/authz-frontend/reference-prototype.html` in a browser.

---

## Step 1 — Decide the screens from the BRD (no code)

> "Read `AGENT.md` §3 and §10 and `docs/guides/AUTHZ-FRONTEND.md` §3. List the
> screens this project needs, which are read-only, and the BRD's words for each
> role and resource. Flag anything §10 leaves unanswered as a §14 question."

Also raise, as §14 questions where the BRD touches them (guide §3): who creates the
domain groups (bootstrap the first administrator with `make authz-grant
CAPABILITIES=…`, then the admin UI or a project script); whether administrators may hold what they administer;
any "own records" rule (a service query, not a restriction); any per-user value
(a group per value); and any hard gate that needs a human confirmation flow.

Settle it with the developer before coding. My access is almost always in;
Capabilities and Events only when there are enough capabilities to look up.
Confirm `AGENT.md §8 → Frontend design` is 🟢 (`frontend/CLAUDE.md`).

---

## Step 2 — Map every control to its capability

> "For each screen and each control on it, write the endpoint it calls and the
> capability that endpoint requires (AUTHORIZATION.md §6a). This table is what
> `useCan` and `RequireCapability` will use."

No role names, no "is admin" flag — a capability per control (rule 1).

---

## Step 3 — Data layer

> "Write `pages/Admin/api.ts` and `hooks.ts` with the types from
> `src/types/authz.ts`, query keys under `["authz", …]`, every request through
> `apiRequest` (F1). Every write is `useAccessMutation(fn, { invalidate: [["authz"]] })`
> (F6)."

Check: no hand-written response types (they exist), no cache patching, people
search debounced and disabled when empty.

---

## Step 4 — Refusals through the shared component

> "Every write and every detail page shows its failure with
> `<Refusal error={mutation.error} />` from `components/Refusal.tsx`, and every
> write is a `useAccessMutation`. No screen reads `err.detail` itself."

`Refusal` already renders `detail` verbatim for 403/409/422, the missing
`capability` for a plain "not permitted", and only "Not found." for 404 (rules 3,
4), and is tested; a screen-made one drifts.

---

## Step 5 — Screens, in order

My access → Groups → Group detail → restriction form → People → (Capabilities →
Events). Build from `components/ui/`; follow the reference prototype for layout
and wording, and `AUTHZ-FRONTEND.md` §4 for what each shows.

Redirect if it tries to:
- work out in advance whether a grant or a membership will be allowed → "Offer it
  and let the server refuse (rule 2)."
- take a member id as text → "Search by email (rule 5)."
- send a nested or SQL row condition → "One `{field, op, value}` per restriction (rule 7)."
- offer tools as something to grant to people → "Tools come with capabilities (rule 8)."

---

## Step 6 — Wire the routes

> "Register the admin routes in `App.tsx` only in per-user mode, each wrapped in
> `RequireCapability` with its list capability (F5). Show the Administration link
> only when `useCan` holds for at least one admin page (F4)."

---

## Step 7 — Static analysis, then tests

`tsc --noEmit` → `eslint` (`frontend/CLAUDE.md` → Static analysis), then the test
list in `AUTHZ-FRONTEND.md` §6, then `make audit` — Task 10 must report nothing
for your screens. A failure names the rule; fix it as `FRONTEND-CONFORMANCE.md`
says rather than opting out.

---

## Step 8 — Try the refusals for real

With `make dev` in per-user mode: appoint yourself with `make authz-grant`, then
grant a capability you do not hold, lift a restriction you are under, and create a
duplicate group. Each must show the server's own words. Then tick C1–C8 of the
checklist (`FRONTEND-CONFORMANCE.md` §4) in the PR.
