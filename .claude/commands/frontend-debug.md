# /frontend-debug — Debug a specific error or unexpected behavior

Debug the issue described by **$ARGUMENTS**.

## How to approach it

### Step 1 — Gather context
Before hypothesizing, read the relevant code:
- Find the file/component related to the error (use grep if needed)
- Read the full component or function where the error originates, not just the line
- Check imports — is the correct function/type being imported?

If $ARGUMENTS contains an error message with a stack trace, parse the trace top-down
and read the first non-library file in the stack.

### Step 2 — Common frontend failure patterns

Check these first before going deeper:

**React / rendering**
- State updated during render (infinite loop) → look for `setState` in the render body
- Stale closure → `useEffect` reading props/state not listed in the deps array
- Missing key or wrong key → list items losing state on reorder
- Selector causing re-render → Zustand store subscribed by value instead of selector

**SSE / streaming**
- Stream started but `.cancel()` never called on unmount → dangling fetch, wasted server work
- `onChunk` updating state but component unmounted → React warning about state update on unmounted component
- Multiple `runChat` calls stacking up → build chats on `useChat()`, which cancels its run on unmount

**Async / data**
- Unhandled promise rejection → `.catch()` missing or error swallowed silently
- Race condition → multiple async calls where only the last should win (use `AbortController`)
- Stale TanStack Query data → query key doesn't include all the variables that affect the result
- `enabled: false` not cleared after auth → query never runs after login

**TypeScript**
- Runtime `undefined` access on indexed data → `noUncheckedIndexedAccess` would catch this
- `Cannot read properties of null` → async data accessed before it loads; check `isPending`

**Imports**
- Named vs default import mismatch → `import { x }` vs `import x`
- Circular imports → causes `undefined` at runtime with no error thrown

### Step 3 — Root cause + fix

State the root cause in one sentence.
Show the minimal code change that fixes it — the actual fix, not a workaround.
If there are multiple ways to fix it, show the best one and briefly note the tradeoff.

### Step 4 — Prevent recurrence

If the same bug class is likely to reappear, add one of:
- A TypeScript type that would have caught it at compile time
- A test that would have caught it at test time
- A comment explaining the non-obvious invariant (socket lifecycle, query key dependency, etc.)

Don't pad with general advice — only add preventions directly relevant to this specific bug.
