# Workflow: PR Prep

Run this before every non-trivial PR. Takes ~10 minutes with Claude and catches
the issues that slip through self-review.

---

## Step 1 — Get the full diff in context

```bash
git diff main...HEAD
```

Paste the output (or let Claude run it) and say:

> "Read this diff. Don't review it yet — just summarize what changed in plain English,
> grouped by concern. I want to confirm you have an accurate picture of what this PR does."

Correct any misunderstanding before the review starts.

---

## Step 2 — Correctness review

> "Review the diff for correctness bugs only. Focus on:
> - Logic errors, off-by-one, incorrect conditionals
> - Async handling: missing awaits, unhandled rejections, race conditions
> - React-specific: stale closures, missing dependency array entries, incorrect key usage
> - Chat: is every chat built on `useChat()` (which cancels its run on unmount), never on `runChat` or `HttpAgent` directly?
> - Data mutations: are we mutating state directly instead of returning new values?
>
> For each bug: file, approximate line, what the problem is, the fix. Skip style issues."

---

## Step 3 — Missing cases

> "What cases does this PR NOT handle that a user could reasonably hit?
> Think: empty state, loading state, error state, concurrent mutations, network drops,
> back-navigation, auth-expired mid-session. List the unhandled cases. Mark each as:
> must-fix / nice-to-have / out-of-scope."

---

## Step 4 — Accessibility

> "Review the UI changes in this diff for accessibility issues:
> - Keyboard navigation: can all interactive elements be reached and activated via keyboard?
> - ARIA: are roles, labels, and descriptions correct?
> - Focus management: after async actions (message sent, form submitted), where does focus go?
> - Screen reader text: any icon-only buttons without `aria-label`?
>
> Show only real issues with specific fixes."

---

## Step 5 — Static analysis gate

Before writing the PR description, confirm the gate passes:

```bash
cd frontend && npx tsc --noEmit && npx eslint src
```

If anything fails, fix it first. A PR that fails static analysis should not be opened.

---

## Step 6 — PR description

> "Write a PR description for this diff. Use this format:
>
> ## What
> [1-2 sentences: what changed]
>
> ## Why
> [1-2 sentences: why this change is needed]
>
> ## How
> [bullet list of implementation decisions worth noting — anything non-obvious]
>
> ## Testing
> [how the reviewer can verify this works]
>
> Keep it under 200 words. Write for a reviewer who knows the codebase but hasn't
> seen this feature."

---

## Step 7 — Final checklist

Ask Claude to verify each item:

> "Check the diff for these items and report pass/fail:
> - [ ] No `console.log` left in production code
> - [ ] No hardcoded API URLs or auth tokens
> - [ ] TypeScript: would `tsc --noEmit` pass?
> - [ ] Tests added or updated for the changed behavior
> - [ ] No commented-out code
> - [ ] No `@ts-ignore` or `as any` introduced without a comment explaining why
> - [ ] SSE useEffect has cleanup (`.cancel()` in the return)
> - [ ] `make audit` reports no Task 10 (frontend conformance) failures, and any
>       `conformance-ignore` it lists has a reason a reviewer would accept"

**If the PR touches authorization or virtual employee screens**, also tick the
conformance checklist for each screen it adds or changes —
`docs/guides/FRONTEND-CONFORMANCE.md` §4 (C1–C5 for every screen, C6–C8 for
authorization screens, C9–C15 for virtual employee screens) — and put the ticked
list in the PR description. These are the rules code cannot check.

---

## Optional: Reviewer perspective

> "Pretend you are a senior frontend engineer reviewing this PR. What questions would
> you ask in the review comments? What would make you request changes?"

This surfaces issues you've normalized by being too close to the code.
