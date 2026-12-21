# Workflow: Bug Hunt

Use this when you have a bug you can't pin down. Designed for bugs that survive
an initial read of the code — the non-obvious ones.

---

## Step 1 — Write the bug report first (2 min)

Before touching Claude, write this out yourself:

```
What I expected: [exact behavior]
What actually happened: [exact behavior + any error messages / console output]
When it happens: [always / sometimes / only after login / only mid-stream]
What I already tried: [list your failed attempts]
```

Being precise here cuts debugging time in half.

---

## Step 2 — Read the error cold

Paste the full error + stack trace (not a summary) and say:

> "Read this error and stack trace. Tell me the execution path that leads to this error,
> starting from user action → event handler → state change → render. Don't suggest a
> fix yet. Just trace the path."

Make Claude show its reasoning before jumping to solutions.

---

## Step 3 — Read the relevant code

> "Read [the specific file/component]. Given the bug report above, what is the
> most likely root cause? Give me your top 3 hypotheses ranked by likelihood."

If Claude jumps to the first hypothesis with a fix, push back:
> "Show me 3 hypotheses before fixing anything."

Multiple hypotheses prevent tunnel vision.

---

## Step 4 — Isolate with targeted questions

Pick the most likely hypothesis and probe it:

> "If hypothesis 1 is correct, what would we see in [related file / state / network request]?
> Read [that file/output] and tell me if the evidence supports or refutes it."

Iterate until one hypothesis has clear evidence.

---

## Step 5 — Minimal reproduction

If the bug is still ambiguous:

> "Write the smallest possible reproduction of this bug — a single component or
> function that demonstrates the failure without any other dependencies."

A minimal repro often reveals the root cause by elimination.

---

## Step 6 — Fix

Once the root cause is confirmed:

> "Write the fix for [confirmed root cause]. Show only the changed lines with
> enough surrounding context to understand where they go. Explain in one sentence
> why this fixes it and not just masks it."

The "why this fixes it" check catches patches that suppress the symptom without
addressing the cause.

---

## Step 7 — Add a regression test

> "Write a test that would have caught this bug before it reached production."

If Claude says "this is hard to test," that's a signal the code needs refactoring
to make it testable — not a reason to skip the test.

---

## Common Cradle frontend bugs that need special prompting

**Chat stream not starting / restarting unexpectedly**
> "Read the code path that calls `chat.send` / `runChat`. Is there a missing or incorrect
> dependency somewhere that causes it to re-run (and thus start a redundant
> stream) on unrelated state changes?"

**Messages duplicating on re-render**
> "Look at how `setMessages` is called in the SSE callbacks. Is any callback
> captured in a closure over a stale `messages` state? Should it use the functional
> updater form `setMessages(prev => [...])`?"

**Infinite re-render loop**
> "Look at all the useEffect hooks and their dependency arrays. For each one,
> tell me if any dependency is an object or function created inline during render
> (which would be a new reference on every render)."

**TanStack Query stale data**
> "Show me the query key for this query and all the variables that affect which
> data should be shown. Is each variable included in the key?"

**Auth token not available when query runs**
> "Check the `enabled` option on this query. Is it guarded by `!!token`? If
> not, the query may fire before the token is loaded from the auth store."

**Race condition**
> "This feature makes multiple async calls. Walk through what happens if the second
> call resolves before the first. Is there any state update that would be incorrect
> in that scenario?"
