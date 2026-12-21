# /frontend-review — Code review focused on frontend quality signals

Review the code specified by **$ARGUMENTS**. If no argument is given, review the
current git diff (`git diff HEAD`).

## How to get the code

- If $ARGUMENTS is a file path → read that file
- If $ARGUMENTS is empty → run `git diff HEAD` and review staged/unstaged changes
- If $ARGUMENTS is a description → find the relevant files with glob/grep first

## What to check (in priority order)

### 1. Correctness bugs
- Off-by-one errors, missing null checks, incorrect async handling
- Stale closures in `useEffect`, missing deps in dependency arrays
- Race conditions in concurrent state updates
- SSE cleanup: is `.cancel()` called in the `useEffect` return?

### 2. React specifics
- Missing `key` props, or index-as-key on reorderable lists
- `useEffect` used for derived state that could be computed during render
- Components that subscribe to the whole Zustand store instead of selecting a slice

### 3. TypeScript quality
- `any` usage, unsafe `as` casts without narrowing
- Missing return types on exported functions
- Props interface missing optional vs required distinction
- Non-null assertions (`!`) without a comment explaining the invariant

### 4. Performance
- Components that re-render on every parent render and should be memoized
- Expensive computations not wrapped in `useMemo`
- Event handlers recreated on every render (missing `useCallback` when passed to memoized children)
- Large bundle imports (full library import vs named import)

### 5. Accessibility
- Interactive elements missing keyboard handlers (`onKeyDown` / `onKeyUp`)
- Images missing `alt` text
- Form inputs missing associated `<label>` or `aria-label`
- Icon-only buttons without `aria-label`
- Focus not managed after async actions (modal close, message send)

### 6. Security
- User-controlled data rendered as HTML without sanitization (`dangerouslySetInnerHTML`)
- API keys or secrets in client-side code or `VITE_*` env vars committed
- Auth token passed as a URL parameter instead of a header

## Output format

Group findings by severity: **Critical** (ship-blocker) → **Major** (fix before merge)
→ **Minor** (nice to fix).

For each finding:
- File and approximate line
- What the problem is (one sentence)
- Concrete fix (show the corrected code, not just a description)

Skip purely stylistic findings unless they violate the conventions in `frontend/CLAUDE.md`.
Don't pad with "looks good" commentary.
