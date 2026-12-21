# Workflow: Performance Audit

Use this when a page is slow, a component re-renders too much, or you're doing a
pre-launch performance check. Each step is independent — run the ones relevant to your issue.

---

## Step 1 — Bundle size

Run first. Catches the cheapest wins.

```bash
cd frontend && npx vite-bundle-visualizer
```

Then:
> "Read the bundle analysis output. List:
> 1. Any dependency over 50kb that has a smaller alternative
> 2. Any dependency that appears in multiple chunks when it should be shared
> 3. Any import that pulls in a full library when only one function is needed
>    (e.g., `import _ from 'lodash'` instead of `import debounce from 'lodash/debounce'`)"

---

## Step 2 — Component re-render audit

Pick the slow component or page and say:

> "Read [ComponentName]. Tell me:
> 1. What triggers a re-render of this component?
> 2. Which child components re-render every time the parent does, and why?
> 3. Which props or state values change on every render due to inline object/array/function creation?
> 4. Where would `useMemo`, `useCallback`, or `React.memo` reduce unnecessary re-renders?
>
> Don't add them yet — just identify where they're needed and whether the cost
> of memoization is worth it (memoization isn't free)."

For Zustand-heavy components:
> "Which Zustand selectors subscribe to more state than they use? Should any be
> split into more granular selectors to avoid unnecessary re-renders?"

Only memoize if: (a) re-renders are measurably slow or (b) a child with `React.memo`
has a prop that's recreated every render.

---

## Step 3 — Data fetching waterfalls

> "Read the data fetching in [page or component]. Draw the dependency graph:
> which fetches wait for other fetches to complete before starting?
> Which fetches could run in parallel using TanStack Query's parallel queries?
> Which fetches could be prefetched before the user navigates to this page?"

For the chat component, also check:
> "Is there a TanStack Query fetch waterfall blocking the chat stream from starting?
> Could the SSE request fire while the initial data is still loading?"

---

## Step 4 — Image and media audit

> "Find all `<img>` tags in the frontend source.
> For each, check:
> - Is `width` and `height` specified (prevents layout shift)?
> - Are large images compressed or served in WebP format?
> - Any images that could be replaced with CSS or SVG?"

---

## Step 5 — Lighthouse / Core Web Vitals triage

If you have a Lighthouse report, paste it and say:

> "Given this Lighthouse report, rank the opportunities by impact-to-effort ratio.
> For the top 3: what specific code change fixes each one? Be concrete — file names,
> what to change, expected impact."

Lighthouse suggestions are often vague. This forces concrete next actions.

---

## Step 6 — Generate the fix

Once you've identified the top issues:

> "Based on the audit above, implement fix #1: [describe the fix].
> Don't change anything else. Show only the changed files."

Fix one thing at a time and measure the impact before moving on.

---

## Benchmarks worth knowing

| Metric | Target |
|--------|--------|
| First JS bundle (gzipped) | < 150kb |
| Largest Contentful Paint | < 2.5s |
| Total Blocking Time | < 200ms |
| Component re-render time | < 16ms (60fps) |
| Unused JS | < 20% of bundle |
