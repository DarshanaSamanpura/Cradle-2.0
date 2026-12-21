# FRONTEND-CONFORMANCE.md — the rules every project's screens keep

> **Audience:** a coding agent (or developer) building a Cradle project's
> authorization screens (`AUTHZ-FRONTEND.md`) or virtual employee screens
> (`VIRTUAL-EMPLOYEES-FRONTEND.md`). Both guides point here for the rules they
> share; read this once, then the guide for the screens you are building.

Cradle ships no screens for either: each project builds its own from its BRD and
design system (`docs/decisions/CRADLE-DECISIONS.md` #10, #16, #37). This page says what
those screens must do, and how Cradle checks it.

---

## 1. Four layers

| Layer | What it guarantees | Where |
|---|---|---|
| **1. Server** | Nothing unauthorised runs or leaks, whatever a screen sends. You cannot break this from the UI. | `@requires` and the service layer (§2) |
| **2. Building blocks** | The right way is the easy way: each rule below lives in shared, tested code. | `frontend/src/lib/`, `frontend/src/components/` |
| **3. `make audit` Task 10** | A screen that goes around a building block fails the build, naming the rule. | `backend/scripts/audit_frontend.py` |
| **4. PR checklist** | What code cannot check is ticked off per screen. | §4, and `frontend/.claude/workflows/03-pr-prep.md` |

A screen that breaks a rule is wrong even if it works: it is not unsafe (layer 1
holds), but it confuses the person using it — a refusal in the wrong words, a raw
409, an approval that keeps failing.

---

## 2. What the server already guarantees

You may rely on these; never re-implement them in the client.

- **Every action is checked**, on every call, against the caller's current
  permissions — hiding a button is a courtesy, not a control.
- **Reach**: an administrator cannot grant what they do not hold; a manager changes
  only what sits beneath their seat. The server says why when it refuses.
- **One seat at a time**: a person holding several positions gets 409
  `seat_required` until they choose.
- **Agents never exceed the seat above**, and a call beyond its limits, or any
  irreversible one, becomes an inbox item instead of running.
- **Approval binds to a version**: approving a proposal the agent has since
  revised is refused with 409; nothing runs.
- **Hidden stays hidden**: rows and columns a person may not see never reach them;
  a case step on a record they cannot read arrives as
  `<resource>:(not visible to you)`; anything out of reach is a 404.
- **The setup assistant only proposes**, and every proposal is checked before it
  is shown; changes are applied through the ordinary endpoints, as the person.

---

## 3. The rules

Each rule names its building block, how it is checked, and how to fix a failure.
`make audit` prints `Task 10 F<n> [file:line]: …` with a link to the rule here.

**When rules run.** F1–F4 always. F5–F7 once a screen uses either UI's endpoints
or types. F8–F11 once a screen uses `/api/org`, `/api/inbox`, `/api/process` or
their types (virtual employee screens). Only your own screens are checked — not
`lib/`, `types/`, the shared components or tests. The route rules (F5, F7) look at
each guarded route and count a guard on the route itself, on a parent `<Route>` it
is nested in (a layout route), or on an element wrapped around the routes.

<a id="f1"></a>
### F1 — Call the backend through `apiRequest`

**Rule:** no `fetch('/api…')` in a screen. Use `apiRequest<T>(path, init, token)`
from `lib/api.ts`, from the page's `api.ts`.
**Why:** a refusal must keep the server's `detail`, `code` and `capability`;
a hand-written `fetch` turns it into "Failed to fetch" and every rule below loses
its input.
**Fix:** `return apiRequest<Page<Group>>("/api/admin/groups", {}, token)` (or `usePagedList`, F12).

<a id="f2"></a>
### F2 — Branch on status and code, never on wording

**Rule:** never compare or search an error's `detail` or `message`
(`=== "…"`, `.includes(…)`, `/…/.test(…)`).
**Why:** the sentence is written for a person and may change; `status` and `code`
are the contract.
**Fix:** `err.status === 409`, `isSeatRequired(err)`, `err.code === "assistant_not_installed"`.

<a id="f3"></a>
### F3 — Show errors with `<Refusal>`

**Rule:** render a request error only as `<Refusal error={…} />`
(`components/Refusal.tsx`); never `{err.detail}` yourself. For a toast,
`refusalText(err)` from `lib/refusal.ts`.
**Why:** `Refusal` shows 403/409/422 `detail` verbatim, names the missing
capability on a plain "not permitted", says only "Not found." for a 404 (which also
covers records out of reach — never hint that something exists), leaves
`seat_required` to the seat gate, and has one sentence for a network failure.
**Fix:** `<Refusal error={mutation.error} />` under the form; keep the dialog open.

<a id="f4"></a>
### F4 — Read what the caller may do only through `useCan`

**Rule:** never read `useEntitlements().data.capabilities` with `includes`,
`some`, `every`… in a screen. Use `useCan("<resource>:<action>")` for a control and
`RequireCapability` for a route.
**Why:** that is how role checks and a client-side reach rule creep in; both drift
from the server. `useCan` takes the exact capability the endpoint needs — no role
names, no "is admin".
**Fix:** `const canGrant = useCan("authz_grant:add")`. To *show* what the caller holds —
marking the capabilities an administrator does not hold in a grant picker — use
`useHeldCapabilities()` (a `Set`, for information only; still offer the action and let
the server answer).

<a id="f5"></a>
### F5 — Guard routes with `RequireCapability`

**Rule:** every route under a guarded prefix — by default `/admin`, `/org`,
`/agents`, `/inbox`, `/process` — is wrapped in `RequireCapability` with the
capability its page lists with.
**Why:** an unentitled person is redirected, never shown a screen that fails or a
403 page that advertises the route.
**Fix:** `<Route path="/inbox" element={<RequireCapability capability="inbox:list"><Inbox /></RequireCapability>} />`.
To change the prefixes, create `frontend/conformance.json` (it is optional; the
defaults apply without it): `{"guardedPrefixes": ["/admin", "/staff"]}`.

<a id="f6"></a>
### F6 — Write access with `useAccessMutation`

**Rule:** a write that can change anyone's access — groups, grants, members,
restrictions, position holders, delegations — is a `useAccessMutation`
(`lib/access.ts`), not a plain `useMutation`.
**Why:** an administrator may just have changed their own access, a manager the
seat they act in; entitlements must refresh or the screen shows stale controls.
**Fix:** `useAccessMutation(grant, { invalidate: [["authz"]] })`.

<a id="f7"></a>
### F7 — Signed-in routes sit inside `SeatGate`

**Rule:** in per-user mode, wrap signed-in routes in `<SeatGate>` inside the auth
guard (as `App.tsx` does).
**Why:** a person holding two seats must choose one before anything loads; without
the gate they meet a raw 409 on every page.
**Fix:** `<RequireAuth><SeatGate><Page /></SeatGate></RequireAuth>`, or once on a
layout route that holds the others. It applies to authorization screens too: a person
acting in a seat has the seat's groups only. A seat switcher in the header uses
`useSeats()` and `useChooseSeat()`.

<a id="f8"></a>
### F8 — Inbox decisions and messages through `lib/inbox.ts`

**Rule:** send decisions with `useDecideItem(itemId)` and messages with
`useSendMessage(itemId)`; never post to `/decision` or `/messages` yourself.
**Why:** approve and correct must carry the version on the person's screen (the
hooks will not type-check without it), and a message must say which version it was
written against; both refresh the inbox after a 409, which means the item moved on.
**Fix:** `const { shown, revised, showLatest } = usePinnedProposal(item)`, then
`decide.mutate({ decision: "approve", version: shown.version })` — the version you
rendered, never "the latest" fetched at click time.

<a id="f9"></a>
### F9 — Setup proposals through `lib/setup.ts`

**Rule:** talk with `useConverse(seatId)`; apply confirmed proposals with
`useApplyProposals(seatId)` / `applyProposals`; never switch on proposal kinds or
call the seat endpoints for them yourself.
**Why:** proposals must be applied in a safe order (a capability before a limit or
a subscription that needs it, unsubscribe before revoke), stop at the first
refusal, and refresh access either way.
**Fix:** show each proposal with `<ProposalCard proposal={p} />` on a card the person
confirms; on their final click, `apply.mutate(confirmed)` and render
`result.failed` with `<Refusal>`. Only kinds no other type shares are checked
(`delegate`, `revoke`, `ask_first`, `subscribe`, `unsubscribe`, `deadline`, `describe`): a map
edge's `"limit"` and an inbox item's `"budget"` are not proposals.

<a id="f10"></a>
### F10 — Rules as sentences, through `<RuleText>`

**Rule:** a limit (`condition`) or filter (`filter`) is shown only as
`<RuleText sentence={…} expression={…} />`, never as the bare expression.
**Why:** a person approved the sentence; the expression is what runs, and stays one
click away for whoever wants it.
**Fix:** `<RuleText sentence={limit.description} expression={limit.condition} empty="No limit" />`.

<a id="f11"></a>
### F11 — Case links through `<CaseRef>`

**Rule:** link a case only with `<CaseRef caseRef={…} />`.
**Why:** a step on a record the viewer cannot read arrives as
`<resource>:(not visible to you)`; it is shown as it comes and never linked, hidden
or guessed at.
**Fix:** `<CaseRef caseRef={step.case} />`, or with `to={(ref) => …}` for your own path;
`linked={useCan("org_process:read_case")}` for someone who cannot open cases.
Registering the case page itself — `<Route path="/process/cases/:caseRef" …>` or
`{ path: "/process/cases/:caseRef" }` — is not a link and needs no opt-out.

### F12 — Lists through `usePagedList`

**Rule:** read a list endpoint — `/api/admin/{principals,groups,invitations,capabilities,
events,tools}`, `/api/org/{agents,templates,people}`, an agent's `/schedules`,
`/api/inbox` — with `usePagedList` (`lib/paging.ts`) or a `lib/` hook built on it.
**Why:** every list answers `{items, next_cursor}` a page at a time
(`CRADLE-DECISIONS.md` #78). Read as an array it is not a list at all; read as one
page it silently stops at the first fifty — the short list nobody notices.
**Fix:** `const people = usePagedList<PrincipalSummary>(["authz", "principals", q],
"/api/admin/principals", { q })`, render `people.items`, and a "Load more" button while
`people.hasMore`. Not yet checked by `make audit`: review it with C-items below.

---

## 4. The checklist — what code cannot check

Tick each that applies, per screen, in the PR (`03-pr-prep.md` Step 7).

**Every screen**
- **C1** A refused write keeps its dialog open with the person's input, and shows `<Refusal>`.
- **C2** Each control is shown by `useCan` on the capability its endpoint requires — no role names.
- **C3** Loading, empty and error states are designed, not blank.
- **C4** `jest-axe` passes; every icon-only button has a label.
- **C5** Routes exist only in per-user mode (`fabric_strategy: "per-user"`).

**Authorization screens** (`AUTHZ-FRONTEND.md`)
- **C6** People are added by email search, never by pasting an id.
- **C7** A restriction holds one row condition; the resource is chosen, not typed.
- **C8** Granting an `irreversible` or `external` capability reads as a deliberate choice.

**Virtual employee screens** (`VIRTUAL-EMPLOYEES-FRONTEND.md`)
- **C9** Agents are marked with an icon distinct from people's initials, wherever they appear (`<AgentIcon>`).
- **C10** A vacant position is visibly marked, with where its items go.
- **C11** An item shows the version being approved; a revision since it was opened is announced, and the decision names the version on screen.
- **C12** Moving an agent seat shows what it would lose before the person confirms.
- **C13** Setup by conversation: every proposal is a card the person confirms, the final list is shown before anything applies, and with no assistant installed the screen offers the seat page instead.
- **C14** The process map has a text alternative listing every connection.
- **C15** Refusals inside the conversation and the chart's side panel use `<Refusal>` too.

---

## 5. What the audit cannot see

The checks read code line by line, so a determined or roundabout version of a mistake
gets past them — the reason the checklist and review remain. Known ones, from the
acceptance build (2026-10-05):
- a request whose path is in a variable (`const url = "/api/…"; fetch(url)`) — F1;
- capabilities read through a `Set` or after destructuring — F4;
- a route whose path is a constant (`path={ITEM_PATH}`) — F5, F7;
- an expression wrapped in a call (`{String(limit.condition)}`) — F10.

To avoid false alarms on a project's own words, some rules look only where the
virtual employee types are in play: a `{patient.condition}`, a `/legal/cases/` route,
an `/api/chat/messages` call or a `{order.detail}` is left alone; F2 and F3 look only at
error-like names (`err`, `error`, `mutation.error`, `grantError`…).

## 6. Opting out

When a check is wrong for a line — a file download that streams, say — put
`// conformance-ignore F<n>: <reason>` on that line or the one above. The reason is
required (one without it does not count), and `make audit` prints every opt-out on
every run, pass or fail, so it is reviewed, not silent. If you find yourself opting
out of the same rule twice, the building block is missing something: raise it
upstream rather than repeating the opt-out.
