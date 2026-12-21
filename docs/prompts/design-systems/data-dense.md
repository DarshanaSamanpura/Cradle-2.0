# Design System: Data-Dense Pro — "Numbers First"

> Load alongside `_base.md`.
> Aesthetic direction: Dark data dashboard. PostHog, Grafana, Sentry, ClickHouse.
> Information density is a feature, not a compromise.
> Every pixel earns its place by carrying data.

---

## Aesthetic intent

For agents that surface metrics, logs, analytics, monitoring, or structured results.
The user comes to read data quickly and act on it — decoration is a distraction.
Dense without being cluttered: hierarchy is achieved through typography size and
colour, not whitespace. Dark mode always — it's easier on the eyes during long sessions
and makes coloured data-viz elements pop.

The one thing users remember: "I could find exactly what I needed in two seconds."

---

## Typography

```css
--ds-font-display: 'IBM Plex Mono', monospace;   /* Google Fonts — data values, headings */
--ds-font-body:    'IBM Plex Sans', sans-serif;   /* Google Fonts — labels, prose */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@300;400;500&display=swap" rel="stylesheet">
```

**Rules:**
- All numeric values and data output: IBM Plex Mono — monospace alignment makes numbers scannable
- Labels, prose, nav, descriptions: IBM Plex Sans
- Heading hierarchy: size + mono weight only — no colour or decorative treatment
- Tabular numbers: `font-variant-numeric: tabular-nums` always on data cells
- Never all-caps on data labels — sentence case reads faster under load

---

## Palette

```css
--ds-bg:           #0D1117;    /* GitHub-dark slate — familiar to technical users */
--ds-surface:      #161B22;    /* card and panel surface */
--ds-surface-2:    #21262D;    /* nested/elevated surface */
--ds-border:       #30363D;    /* subtle grid lines */
--ds-border-strong:#484F58;    /* separators, active borders */
--ds-text:         #E6EDF3;    /* primary text */
--ds-text-muted:   #7D8590;    /* secondary labels, units */
--ds-accent:       #F97316;    /* amber-orange — Grafana energy */
--ds-accent-hover: #EA6C0A;
--ds-accent-dim:   rgba(249, 115, 22, 0.15);  /* for bg highlights */
--ds-positive:     #3FB950;    /* green — metric up/good */
--ds-negative:     #F85149;    /* red — metric down/alert */
--ds-neutral:      #58A6FF;    /* blue — neutral data */
--ds-error:        #F85149;
--ds-success:      #3FB950;
```

**Rules:**
- Use semantic colours for data status (positive/negative/neutral) — not just accent
- `--ds-accent-dim` for row highlights and selected states — avoid opaque fills on dark bg
- Never use the accent for plain body text — reserve it for CTAs and live/active indicators

---

## Shape & spacing

```css
--ds-radius:    4px;     /* functional rounding — not decorative */
--ds-radius-lg: 6px;
--ds-radius-xl: 8px;
```

**Density rules:**
- Base unit: 4px
- Row height: 36px standard, 28px compact, 48px comfortable
- Cell padding: 8px horizontal, 6px vertical — tight
- Section separation: border-bottom only, no extra margin
- Sidebar / panel padding: 12px — not 24px
- Cards: 16px internal padding (not 24px — this is a data tool)

---

## Motion

```css
--ds-duration: 100ms;
--ds-easing:   ease-out;
```

**Rules:**
- Data tools do not bounce, spring, or scale — it signals unreliability
- Row hover: background colour change only (100ms, no transform)
- New data appearing: fade-in 150ms — no slide, no pop
- Metric updates: number count-up animation is the ONE allowed indulgence (200ms)
- No page-load stagger — data should appear as a unit, not as theatre

```css
@keyframes ds-fade-in {
  from { opacity: 0; }
  to   { opacity: 1; }
}

/* Number update flash */
@keyframes ds-value-update {
  0%   { color: var(--ds-accent); }
  100% { color: var(--ds-text); }
}
```

---

## Component specs

### Button

```tsx
// Primary (action in data context — compact)
<button className="px-3 py-1.5 bg-[var(--ds-accent)] text-white text-xs font-medium
                   font-[family-name:var(--ds-font-body)]
                   rounded-[var(--ds-radius)]
                   hover:bg-[var(--ds-accent-hover)]
                   transition-colors duration-[100ms]
                   disabled:opacity-40">
  Export
</button>

// Ghost (secondary data action)
<button className="px-3 py-1.5 border border-[var(--ds-border-strong)] text-[var(--ds-text-muted)]
                   text-xs font-medium font-[family-name:var(--ds-font-body)]
                   rounded-[var(--ds-radius)]
                   hover:border-[var(--ds-text)] hover:text-[var(--ds-text)]
                   transition-colors duration-[100ms]">
  Filter
</button>
```

### Metric card

```tsx
<div className="bg-[var(--ds-surface)] border border-[var(--ds-border)] p-4
                rounded-[var(--ds-radius-lg)]">
  <div className="text-xs font-medium text-[var(--ds-text-muted)]
                  font-[family-name:var(--ds-font-body)] mb-1 uppercase tracking-wider">
    Total Requests
  </div>
  <div className="text-2xl font-semibold text-[var(--ds-text)]
                  font-[family-name:var(--ds-font-display)] tabular-nums">
    1,284,302
  </div>
  <div className="text-xs text-[var(--ds-positive)] mt-1 font-[family-name:var(--ds-font-body)]">
    ↑ 12.4% vs last week
  </div>
</div>
```

### Input

```tsx
<input className="w-full px-3 py-1.5 bg-[var(--ds-surface-2)] border border-[var(--ds-border)]
                  text-sm text-[var(--ds-text)] font-[family-name:var(--ds-font-display)]
                  placeholder:text-[var(--ds-text-muted)]
                  rounded-[var(--ds-radius)]
                  focus:outline-none focus:border-[var(--ds-accent)]
                  transition-colors duration-[100ms]" />
```

### Chat message (agent)

```tsx
<div className="border-l-2 border-[var(--ds-accent)] pl-3 py-1 mb-3">
  <span className="text-[10px] font-medium text-[var(--ds-accent)]
                   font-[family-name:var(--ds-font-display)] tracking-wider block mb-1">
    AGENT
  </span>
  <p className="text-sm text-[var(--ds-text)] font-[family-name:var(--ds-font-body)]
                leading-relaxed">
    {content}
  </p>
</div>
```

---

## What to avoid

- No rounded corners beyond 8px — this is a professional tool, not a consumer app
- No decorative illustrations or icons that don't carry information
- No full-bleed coloured backgrounds on cards — only `--ds-surface` or `--ds-surface-2`
- No skeleton loaders with animation — use instant render + opacity fade
- No pagination with numbered buttons — use load-more or virtual scroll
- No "dark purple" or "deep navy" — use the specific `#0D1117` slate
- No warm tones in the neutral palette — everything is cool/neutral except the accent
