# Cradle Frontend — Claude Code Conventions
# Adapted from the claude-code-frontend-pack react-vite template.
# Read this alongside the root cradle/CLAUDE.md (platform-wide rules and static analysis gate).

## Stack
- React 19, TypeScript 5 (strict), Vite 6
- React Router v7 (pinned — all routing goes through this)
- TanStack Query v5 for server state
- Zustand v5 for client/UI state
- Tailwind CSS v3
- Vitest + Testing Library (no Playwright in this project)

## Before writing any component code

Confirm `AGENT.md §8 → Frontend design` is 🟢 and load the named prompt file.
If it's 🔴, stop — run the design interview (`docs/protocols/BRD-INTERVIEW.md` →
"Frontend design — the visual interview") before writing
a single line of component code.

## Feature development order

For multi-step features, follow this sequence: TypeScript types → API functions +
TanStack Query hooks → UI components → wire to router → tests. See
`frontend/.claude/workflows/01-feature-from-scratch.md` for the full step-by-step playbook.

## Folder Structure

```
src/
  App.tsx                ← router setup, root providers, health probe
  main.tsx               ← React DOM mount
  index.css              ← global styles + Tailwind directives
  lib/
    api.ts               ← HTTP client to /api/* — all fetch logic lives here
    agui.ts              ← chat over AG-UI (@ag-ui/client): runChat() — do not bypass
    chat.ts              ← useChat(): a chat's messages, activity and cards, for any chat screen
    utils.ts             ← cn() and shared utilities
    entitlements.ts      ← useEntitlements() / useCan() / useHeldCapabilities() — what the user may do (per-user mode)
    access.ts            ← useAccessMutation() — writes that change access also refresh entitlements
    refusal.ts           ← refusalText() — the words <Refusal> shows, for a toast
    seats.ts             ← useSeats() / useChooseSeat() / useActingSeatId() — the seat the person acts in (per-user mode)
    inbox.ts             ← useInbox(), useInboxItem(), usePinnedProposal(), useDecideItem() (needs the version on screen), useSendMessage()
    setup.ts             ← setup assistant: useSetupAssistant(), useConverse(), useApplyProposals() / applyProposals()
    memory.ts            ← an agent seat's memory instructions: useSetMemory(), useDraftMemory(), MEMORY_PARTS
    schedules.ts         ← an agent seat's schedules: useSchedules(), useCreateSchedule(), useUpdateSchedule(), useDeleteSchedule()
    screen.ts            ← the Assistant panel's screen: useScreenDescription(), useFillableForm(), FILLED_CLASS
  pages/                 ← one file per route
    Chat.tsx
    Login.tsx
    Register.tsx
  pages/<Page>/
    components/          ← UI components scoped to a single page
    hooks.ts             ← TanStack Query wrappers for this page
    api.ts               ← query/mutation functions for this page
  components/
    ui/                  ← shared component library — see "Component Library" below
    RequireCapability.tsx ← route guard: render only for a user holding a capability
    Refusal.tsx          ← shows any request error: the server's words, 404 only "Not found."
    RuleText.tsx         ← a limit or filter: the approved sentence, the expression behind a disclosure
    CaseRef.tsx          ← a case link; "<resource>:(not visible to you)" shown as is, never linked
    ProposalCard.tsx     ← a setup assistant proposal in plain words, for the card a person confirms
    MemoryField.tsx      ← an agent seat's memory instructions: four parts, Suggest, Save
    AgentIcon.tsx        ← the robot that marks an agent wherever one appears
    SeatGate.tsx         ← shows SeatChooser in place of the page until a multi-seat person chooses
    SeatChooser.tsx      ← the plain seat list SeatGate uses; restyle or replace per project
    ScreenProvider.tsx   ← holds the current screen and its open form, around the signed-in routes
    AssistantPanel.tsx   ← the Screen Assistant beside every screen: fills, sources, Undo fill
    InterruptCard.tsx    ← what an agent waits on, answered in the chat: approve / reject / Later, or an answer
  store/
    auth.ts              ← Zustand auth state (token, email, clear)
  types/
    authz.ts             ← Entitlements, RowFilter, Predicate, and every /api/admin/* response shape
    org.ts               ← seats, the chart, templates, agent seats, spend (/api/me/seat*, /api/org/*)
    inbox.ts             ← inbox items, proposals, messages, decisions (/api/inbox*)
    process.ts           ← the process map, a case, bottlenecks (/api/process/*)
    screen.ts            ← the screen description, fill events, an undone fill
    agui.ts              ← whom a chat is with (ChatTarget), approval cards, answers
```

Grow the structure as the agent grows. Promote to `components/` or `lib/` only when
two pages need the same thing. Start close to the consumer; extract upward, not preemptively.

## Component Library (components/ui/)

23 shared, hand-rolled primitives live in `src/components/ui/<Name>/` — no Radix/shadcn/MUI/Chakra
runtime dependency (see `docs/prompts/design-systems/_base.md` rule 5). Prefer these over ad-hoc
markup; only build a bespoke component when nothing here fits.

Every component consumes the `--ds-*` CSS variables declared in `index.css` (defaults for this
pristine starter). Once `AGENT.md §8 → Frontend design` is locked, the chosen preset overwrites
those variables and every component reskins automatically — component code never changes per preset.

| Category | Components |
|---|---|
| Primitives | Button, Input, Textarea, Label, Badge, Avatar, Spinner, Separator, Skeleton, Card |
| Form controls | Checkbox, RadioGroup, Switch, Select |
| Overlay | Dialog, Popover, Tooltip, DropdownMenu |
| Feedback / disclosure | Alert, Toast (+ Toaster + `useToast`/`toast()`), Accordion, Tabs, Progress |

Notes on the hand-rolled overlay components (no Radix, so read before editing):
- `Dialog` wraps the native `<dialog>` element (`showModal()`/`close()`) for a real focus trap,
  Escape-to-close, and top-layer stacking — don't replace this with a hand-built focus trap.
- `Select` wraps a native `<select>` (styled trigger, native listbox) rather than a custom listbox.
- `Popover`/`DropdownMenu` use the internal `useClickOutside`/`useEscapeKey` hooks in
  `components/ui/internal/` for dismissal — reuse them for any new overlay component instead of
  reimplementing outside-click/Escape handling.

Import per component (no aggregating barrel — see "What NOT to Do"):
```tsx
import { Button } from "../../components/ui/Button";
```

## Data Fetching — TanStack Query

All server state goes through TanStack Query. Every request goes through `apiRequest`
(`lib/api.ts`), so a failure is an `ApiError` with the server's `detail` and `code` —
raw `fetch` to `/api` outside `lib/` fails `make audit` (rule F1).

```tsx
// pages/SomePage/api.ts
import { apiRequest } from "../../lib/api"

export function getSomeData(token: string): Promise<SomeData[]> {
  return apiRequest<SomeData[]>("/api/some-endpoint", {}, token)
}

// pages/SomePage/hooks.ts
export function useSomeData() {
  const token = useAuth((s) => s.token)
  return useQuery({
    queryKey: ["some-data", token],
    queryFn: () => getSomeData(token!),
    enabled: !!token,
  })
}

// In the component
function SomePage() {
  const { data, isPending, error } = useSomeData()
  if (isPending) return <Spinner />
  if (error) return <Refusal error={error} />
  return <div>{/* render data */}</div>
}
```

Mutations: use `useMutation` + `queryClient.invalidateQueries({ queryKey: [...] })` on success.
A write that can change anyone's access (groups, grants, members, restrictions, holders,
delegations) uses `useAccessMutation` (`lib/access.ts`) instead, which also refreshes
entitlements (rule F6). Show every failure with `<Refusal error={...} />`
(`components/Refusal.tsx`) — never `err.detail` yourself (rule F3).

## Chat — AG-UI

Chat is AG-UI (`CRADLE-DECISIONS.md` #112): each message is one AG-UI run, posted with
`@ag-ui/client` to the endpoint of whom the chat is with, its events streamed back. It is
**not** a TanStack Query pattern — a run per turn, nothing held open. Build a chat screen
on `useChat()` (`lib/chat.ts`), which runs `runChat()` (`lib/agui.ts`) and cancels the
run on unmount or token change:

```tsx
const target = useCallback((): ChatTarget => ({ kind: "seat", seatId }), [seatId])
const chat = useChat(target)
// chat.items: person / agent / error / refused messages, and "waiting" cards
// chat.activity: "Searching documents" while the agent works — by tool name only
// chat.busy, chat.send(text), chat.answer(interruptId, answer)
```

- **Every chat names whom it is with** — `{ kind: "buddy" }` (the person's own buddy,
  `buddy:chat`; with `screen` it may consult the Screen Assistant, #114, #115),
  `{ kind: "seat", seatId }` (`org_agent:chat`; list the seats they manage with
  `GET /api/org/agents`), `{ kind: "screen", screen }` (the Assistant panel for a person
  without a buddy), or `{ kind: "agent" }` (the single-user starter). There is no chat
  with no agent named.
- **Another agent speaking** — the Screen Assistant a buddy consulted — is an `agent`
  item with `by` set (from AG-UI's `SUBAGENT_STARTED`); show the name above its text.
- **Refused before the stream** (not managed, vacant seat, not permitted) is a `refused`
  item with the `ApiError` — show it with `<Refusal>`. A run that could not go on
  (stopped, out of budget) is an `error` item in the agent's words.
- **What the agent waits on** — an approval or a question it raised to the person
  chatting — arrives as `waiting` items: render each with `<InterruptCard>`, answered
  with `chat.answer` (#113). The answers go back together; a new message answers the
  open cards "later". The same item is in the person's inbox.
- **The Assistant panel** is `<AssistantPanel>`; it adds the fill note and Undo
  (`lib/screen.ts`, `docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md` → "The Assistant panel").

Never `fetch('/api/agui/...')` in a component, and never build an `HttpAgent` outside
`lib/agui.ts`: it is where the cancel flag, the refusal mapping and the fill all live.

## Authorization — gating what the user sees

Per-user mode only. The backend's authorization framework
(`docs/reference/AUTHORIZATION.md`) decides every call; the frontend only mirrors it so
users are not shown what they cannot use. Use the shared layer — never re-derive it:

```tsx
import { useCan } from "../lib/entitlements"
import { RequireCapability } from "../components/RequireCapability"

const canRun = useCan("payroll:run")          // false while loading — hide first
{canRun && <Button onClick={run}>Run payroll</Button>}

<Route path="/payroll" element={
  <RequireCapability capability="payroll:list"><Payroll /></RequireCapability>
} />                                          // unentitled → redirected, never a 403 page
```

- **A courtesy, not a control.** The server checks every call again. Never compute
  anything stricter in the client — in particular not the admin "reach" rule — since a
  second implementation drifts from the server's.
- **Show refusals verbatim, with `<Refusal error={err} />`.** A failed request throws
  `ApiError` (`lib/api.ts`) with `status`, `detail` and, on a plain "not permitted",
  `capability`; `Refusal` renders it by the rules below, so screens never do. A 403/409/422 `detail`
  is written for a human (`cannot grant payroll:run: … beyond your reach`) — render
  `err.detail` as is; never rephrase it. A 404 says only "not found": it also covers
  another tenant's records, and the UI must not hint otherwise.
- **After a write that can change the caller's own access** (anything touching groups,
  grants, members or restrictions), invalidate `ENTITLEMENTS_KEY` as well as your own keys.
- A 401 from entitlements clears the token, so the user signs in again.

**Building access-administration screens or a "My access" page?** The template ships none —
each project builds its own. Read `docs/guides/AUTHZ-FRONTEND.md` (the rules, the screens, the
BRD → screens mapping), open `docs/guides/authz-frontend/reference-prototype.html` in a browser,
and follow `.claude/workflows/05-authz-admin.md`.

## Seats — acting in one position

Per-user mode only. A person may hold several positions on the organization chart and acts in
one at a time (`docs/reference/VIRTUAL-EMPLOYEES.md` §2). Until they choose, every request is
refused with a 409 carrying `code: "seat_required"`. The choice travels in the token, so
choosing a seat re-issues it, and everything token-keyed refetches. That includes entitlements:
what a person may do is their seat's, not their own.

- **Signed-in routes sit inside `<SeatGate>`**, inside the auth guard (see `App.tsx`). Holding
  no seat or one passes straight through; holding several with none chosen shows the chooser in
  place of the page. A request that comes back `seat_required` mid-session (someone was
  appointed to a second position) makes the gate offer the choice again.
- **A seat switcher** (say, in a header) is the project's to build, on `useSeats()` and
  `useChooseSeat()`. Never call `api.chooseSeat` and set the token yourself: `useChooseSeat`
  also refetches every query, since everything visible may change with the seat.
- **Tell `seat_required` apart with `isSeatRequired(err)`**, never by matching `detail`. Every
  other 409 is a conflict to show verbatim.
- **Key queries by token, as `useEntitlements` does** (`[..., token]`), so a seat change can
  never show one seat's data under another.

**Building virtual employee screens** (seats, chart, agent seats, inbox, process)? The template
ships none — each project builds its own. Read `docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md`, open
`docs/guides/virtual-employees-frontend/reference-prototype.html` in a browser, and follow
`.claude/workflows/06-virtual-employees.md`. They use the shared pieces above instead of their own: inbox decisions and messages only through `lib/inbox.ts`, setup
proposals only through `applyProposals`, limits and filters only through `RuleText`, case
references only through `CaseRef`. `make audit` checks each (rules F7–F11).

## State Management

| What | Where |
|------|-------|
| Server state (API responses) | TanStack Query — never Zustand |
| Chat streaming (draft message) | `useState` local to the page that owns the socket |
| Auth (token, email, logged-in user) | `store/auth.ts` — read with `useAuth()` |
| What the user may do | `useEntitlements()` / `useCan()` — server state, so TanStack Query |
| The seat the person acts in | the token in `store/auth.ts`; read with `useSeats()`, change with `useChooseSeat()` |
| UI state (modals, filters, sidebar) | Zustand store |
| Ephemeral form/interaction state | `useState` |

Reading auth state: `const token = useAuth((s) => s.token)` — always use the selector form.
Logging out: call `useAuth((s) => s.clear)()` — it clears both token and email.

## Component Conventions

Named exports for shared components in `src/components/`.
Page components in `src/pages/` may use default exports to match the existing pattern.
One component per file. Filename matches component name: `UserCard.tsx`.

```tsx
// components/UserCard.tsx
export function UserCard({ user, className }: UserCardProps) {
  return <div className={cn("rounded border p-4", className)}>...</div>
}

interface UserCardProps {
  user: User
  className?: string
}
```

Accept `className` on any component that renders a root DOM element.
Use `React.forwardRef` when the component needs to expose a DOM ref.

## cn() Utility

`src/lib/utils.ts` exports `cn()` via `clsx` + `tailwind-merge`:

```tsx
// src/lib/utils.ts
import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
```

## TypeScript

No `any`. No unsafe `as` casts without a narrowing guard first.
Use type guards for narrowing instead of `as`. Use `satisfies` for literal constraints.
Add explicit return types on exported functions.
Keep `"strict": true` in `tsconfig.json` — never relax it.

## Styling

Tailwind v3. Use `cn()` from `lib/utils` for conditional classes.

```tsx
import { cn } from "../lib/utils"

<button
  className={cn(
    "px-4 py-2 rounded text-sm font-medium",
    variant === "ghost" && "bg-transparent text-gray-600",
    className
  )}
/>
```

Mobile-first (`md:`, `lg:`). No arbitrary values when a Tailwind scale token exists.
Add new colors and fonts to `tailwind.config.js` — don't hardcode inline.

## Error Handling

Add an `<ErrorBoundary>` at the router level when the project has one (the template ships none).
API errors: throw in query functions (`apiRequest` does) so TanStack Query exposes them; show them with `<Refusal>`.
Show only safe messages to users — full errors go to the console (dev) or a logging service (prod).

## Static Analysis

See root `cradle/CLAUDE.md → Static analysis` for the mandatory per-sub-task gate.
Short version: `tsc --noEmit` → `eslint` on every modified TypeScript file.
This runs **before** writing tests — not after. See `frontend/eslint.config.js` for the config.

## Testing

Vitest for units and component tests. Testing Library — query by role, not test-id.
Mock the API layer (`lib/api.ts`), not the components or hooks.
Wrap components needing TanStack Query in `<QueryClientProvider client={testQueryClient}>`.
For chat screens, mock `fetch` with AG-UI streams (`tests/agui-stream.ts`) so the real
`@ag-ui/client` — and its own checks of event order — runs in the test.

`jest-axe` is wired globally in `tests/setup.ts` (`expect.extend(toHaveNoViolations)`) — a11y
tests just `import { axe } from "jest-axe"` and call `expect(await axe(container)).toHaveNoViolations()`,
no per-file `expect.extend` needed.

```tsx
// tests/setup.ts — import in vitest.config.ts
import "@testing-library/jest-dom"
import { expect } from "vitest"
import { toHaveNoViolations } from "jest-axe"

expect.extend(toHaveNoViolations)
```

```tsx
// In a component test
const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

render(
  <QueryClientProvider client={queryClient}>
    <MemoryRouter>
      <SomeComponent />
    </MemoryRouter>
  </QueryClientProvider>
)
```

## Environment Variables

Only `VITE_`-prefixed variables are exposed to the client. When the project needs one, centralize
them in a `src/lib/env.ts` it creates (the template has none yet):

```tsx
// src/lib/env.ts — never use import.meta.env.VITE_* inline
export const env = {
  apiUrl: import.meta.env.VITE_API_URL ?? "http://localhost:8000",
} as const
```

## Slash commands & workflows

**Slash commands** (in root `.claude/commands/` — available project-wide):
- `/frontend-component <Name>` — scaffold a component with a11y + ref-forwarding tests
- `/frontend-debug <description>` — structured multi-hypothesis debugging flow
- `/frontend-refactor <target>` — behavior-preserving refactor checklist
- `/frontend-review [file]` — frontend-specific code review (correctness → React → TS → perf → a11y → security)

**Playbook workflows** (in `frontend/.claude/workflows/` — open and follow the steps):
- `01-feature-from-scratch.md` — end-to-end feature build: spec → types → data layer → UI → wire → tests → static analysis
- `02-bug-hunt.md` — structured debugging: write the report → trace cold → 3 hypotheses → isolate → fix → regression test
- `03-pr-prep.md` — pre-PR checklist: correctness, missing cases, a11y, static analysis gate, PR description
- `04-perf-audit.md` — bundle size, re-render audit, fetch waterfalls, Lighthouse triage
- `05-authz-admin.md` — authorization screens: BRD → screens → capability per control → data layer → refusals → screens → routes → tests
- `06-virtual-employees.md` — seats, chart, agent seats, inbox and process screens, the same way

**Rules for both** — and how `make audit` Task 10 checks them (F1–F11), plus the PR checklist
(C1–C15) — are in `docs/guides/FRONTEND-CONFORMANCE.md`.

## What NOT to Do

- `fetch` or `useEffect` for server data fetching → use TanStack Query
- `fetch('/api/agui/...')` or `new HttpAgent(...)` in components → use `useChat()` / `lib/agui.ts`
- Server state (API responses) in Zustand → TanStack Query owns that
- `import.meta.env.VITE_*` scattered inline → centralize in `lib/env.ts`
- Prop drilling past 2 levels → lift to Zustand or context
- Barrel files that re-export everything → hurts TypeScript performance
- Relaxing `tsconfig.json` strict flags — find the correct type instead
