# Workflow: Build a Feature from Scratch

Use this when you need to implement a complete feature end-to-end in the Cradle frontend.
Give Claude the feature spec (or describe it yourself) and run through this sequence.

---

## Step 1 — Spec clarification (5 min)

Paste your feature spec or describe the feature. Then ask:

> "Before we start coding, tell me: what are the 3 things most likely to go wrong
> with this implementation? What edge cases should we handle on day one vs defer?"

Don't skip this. Claude will surface non-obvious constraints (auth boundaries, SSE
state interactions, query invalidation timing) before they become bugs in PR review.

---

## Step 2 — Locate the right insertion points (2 min)

> "Read the frontend codebase structure and tell me exactly where this feature should live.
> Which existing files will need to change, and what new files should we create?
> Don't write any code yet."

Review the plan. Correct any wrong assumptions about the project structure before coding starts.
Reference `frontend/CLAUDE.md → Folder Structure` for the expected layout.

---

## Step 3 — Types and data model first

> "Write the TypeScript types and interfaces for this feature. Include the API response
> shape, the component props, and any form/mutation input types. No implementation yet."

Get the types right before writing a line of logic. Types are the spec — if they're
wrong, the implementation will be wrong.

---

## Step 4 — Server layer (data fetching / mutations)

> "Write the API functions and TanStack Query hooks for this feature in `lib/api.ts`
> (or a page-level `api.ts`). Include the query key, error handling, and optimistic
> update if applicable. No UI yet."

If the feature is a chat with an agent, say:

> "This feature is a chat. Build it on `useChat()` from `lib/chat.ts` (AG-UI, through
> `lib/agui.ts`) with the right `ChatTarget`, and render waiting items with
> `<InterruptCard>`."

---

## Step 5 — UI implementation

> "Now build the UI components for this feature using the types and data layer we already
> defined. Compose them from `src/components/ui/` (Button, Input, Card, Dialog, etc. — see
> `frontend/CLAUDE.md → Component Library`) rather than hand-rolling markup. Only write a new
> primitive if the library genuinely has nothing that fits."

Claude will reference the types from Step 3 and the data layer from Step 4.
If it tries to redefine them, redirect: "Use the types we already defined."
If it hand-rolls a button/input/modal instead of using the library, redirect:
"Use the existing component from src/components/ui/ instead."

---

## Step 6 — Wire it up

> "Connect the components to the router in `App.tsx` if this is a new page.
> Show me exactly what files change and what the final import tree looks like."

---

## Step 7 — Tests

> "Write tests for this feature:
> 1. Unit tests for any utility functions or pure business logic
> 2. Component tests for the main UI component (happy path + error state + loading state)
> 3. For chat screens, mock `fetch` with AG-UI streams from `tests/agui-stream.ts`
>    so the real `@ag-ui/client` runs"

---

## Step 8 — Static analysis + self-review

> "Run the static analysis gate (`tsc --noEmit` then `eslint`) and fix any issues.
> Then do a final review of everything you just wrote. Check for:
> - Any `any` types introduced
> - Missing loading or error states in the UI
> - SSE cleanup (`.cancel()`) in useEffect returns
> - Accessibility (keyboard nav, ARIA, focus management after mutations)"

---

## Tips

- Run this sequence in a single Claude Code session with the project `frontend/CLAUDE.md` loaded
- Steps 3–5 can be combined for small features; keep them separate for complex ones
- If Claude drifts from the architecture at any step, paste the relevant section of
  `frontend/CLAUDE.md` into the prompt as a reminder
- For backend changes that accompany this feature, follow the BRD workflow in root `cradle/CLAUDE.md`
