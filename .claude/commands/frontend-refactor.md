# /frontend-refactor — Refactor code without changing behavior

Refactor the code described or pointed to by **$ARGUMENTS**.

## What to do first

1. Read the target file(s) specified in $ARGUMENTS
2. If $ARGUMENTS is vague (e.g., "the chat state"), use grep/glob to find the relevant files
3. Identify what behavior must be preserved before touching anything

## Refactoring goals (apply only what's relevant)

### Reduce complexity
- Extract logic > 20 lines into named functions with clear intent
- Replace deeply nested conditionals with early returns
- Name magic numbers/strings as constants

### Improve component structure
- Split components doing more than one thing
- Move state up or down to its correct owner
- Extract repeated JSX into a component when the same structure appears 3+ times
- Move inline event handlers out if they're longer than 1–2 lines

### Clean up data fetching
- Replace `useEffect` + `useState` fetch patterns with TanStack Query hooks
- Deduplicate query keys — centralize them in a `queryKeys.ts` file
- Move fetch logic out of components into `lib/api.ts` or page-level `api.ts` files

### SSE cleanup
- If `runChat` is called directly in a component, move it onto `useChat()`
  (`lib/chat.ts`), which holds the run and cancels it on cleanup

### TypeScript
- Replace `any` with proper types — infer from usage, don't guess
- Collapse overly verbose types using utility types (`Partial`, `Pick`, `Omit`)
- Remove redundant type assertions when TypeScript can already infer correctly

### Dead code
- Remove commented-out code
- Remove unused imports and exports
- Remove props that are passed but never used

## Constraints — do not change

- Public API: exported function signatures, component prop interfaces
- Behavior: what the code does, not how it does it
- Tests: refactor the implementation, not the tests (unless tests are also in scope)

## Output format

Show the refactored file(s) with a brief summary of what changed and why at the top.
If the refactor is large, list the changes as bullets before the code, then show the
full updated file. Don't show diffs — show the final state.

If any change carries a behavior risk, flag it explicitly before showing the code.
