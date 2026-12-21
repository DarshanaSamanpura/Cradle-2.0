# Design System: Luthen — "Professional Teal · Light Analytics"

> Load alongside `_base.md`.
> Aesthetic direction: Clean B2B analytics product. Light mode. Single teal accent.
> Reference: Luthen Lens / Luthen billing platform.
> Professional without being austere — data is readable, not theatrical.

---

## Aesthetic intent

For agents that surface analytics, billing, usage metrics, or structured data
in a professional B2B context. The user is an analyst or operator who needs
to read and act on data quickly, in a clean light interface they can use
all day without fatigue.

The single teal accent does all the expressive work — charts, avatars,
active states, badges — everything else is white, light gray, and charcoal.
No gradients, no decorative illustration. Density is moderate: not cramped
like a monitoring dashboard, not airy like a consumer app.

The one thing users remember: "It felt reliable and easy to read."

---

## Typography

```css
--ds-font-display: 'Inter', sans-serif;   /* Google Fonts — headings, metrics, nav */
--ds-font-body:    'Inter', sans-serif;   /* same family, lighter weight for body */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
```

**Rules:**
- All text uses Inter — differentiate hierarchy through weight and size, not typeface
- Metric values: weight 600–700, tabular nums, 24–32px
- Nav labels: weight 400, 13px
- Card headings: weight 600, 14px
- Body / agent responses: weight 400, 14px, line-height 1.6
- Never all-caps except for very small secondary labels (8–9px, tracking-wider)
- `font-variant-numeric: tabular-nums` on all numeric values

---

## Palette

```css
--ds-bg:           #F9FAFB;    /* near-white page background */
--ds-surface:      #FFFFFF;    /* card, panel, sidebar surface */
--ds-surface-2:    #F3F4F6;    /* nested surface, hover state */
--ds-border:       #E5E7EB;    /* default border, dividers */
--ds-border-strong:#D1D5DB;    /* stronger separator */
--ds-text:         #111827;    /* primary text */
--ds-text-muted:   #6B7280;    /* secondary labels, placeholders */
--ds-text-xmuted:  #9CA3AF;    /* tertiary — timestamps, units */
--ds-accent:       #3DBDBA;    /* teal — charts, avatars, active states, badges */
--ds-accent-hover: #2EA8A5;
--ds-accent-dim:   rgba(61, 189, 186, 0.10);  /* active sidebar bg, focus ring */
--ds-accent-dark:  #1A3C3C;    /* user message bubble — very dark teal */
--ds-positive:     #10B981;    /* green — metric up */
--ds-negative:     #EF4444;    /* red — metric down / alert */
--ds-neutral:      #6B7280;    /* gray — no change */
--ds-error:        #EF4444;
--ds-success:      #10B981;
```

**Rules:**
- `--ds-accent` is the only non-neutral color in the UI — use it consistently
  for: active nav border, chart fills, avatar backgrounds, badge backgrounds,
  send button, new session CTA, focus rings
- `--ds-accent-dark` is used exclusively for the user chat bubble — not elsewhere
- Never use accent for body text or decorative elements that don't carry meaning
- `--ds-surface-2` for hover states and nested panels — not a new card color

---

## Shape & spacing

```css
--ds-radius:    6px;     /* buttons, inputs, small elements */
--ds-radius-lg: 10px;    /* cards, panels */
--ds-radius-xl: 20px;    /* chat bubbles, pills */
--ds-radius-full: 9999px; /* badges, avatar, full pill */
```

**Spacing rules:**
- Base unit: 4px
- Card internal padding: 20px
- Sidebar padding: 16px vertical, 12px horizontal
- Nav item padding: 8px 12px
- Metric card: 16px padding, metric value 28px font
- Row height for list items: 40px
- Input bar height: 44px
- Section gaps inside cards: 16px
- Subtle dot-grid texture on chat area background (see component spec below)

---

## Shadows

```css
--ds-shadow-sm: 0 1px 3px rgba(0,0,0,0.06), 0 1px 2px rgba(0,0,0,0.04);
--ds-shadow:    0 4px 12px rgba(0,0,0,0.06), 0 1px 3px rgba(0,0,0,0.04);
--ds-shadow-lg: 0 8px 24px rgba(0,0,0,0.08), 0 2px 6px rgba(0,0,0,0.04);
```

Cards use `--ds-shadow-sm`. Dropdowns and modals use `--ds-shadow`.

---

## Motion

```css
--ds-duration: 150ms;
--ds-easing:   ease;
```

**Rules:**
- Interactions are responsive, not theatrical — 150ms max on hover states
- No scale transforms on buttons — color change only
- Sidebar active state transitions: border color + background, 150ms
- Chart bars: appear immediately on load, no animation — data loads as a unit
- No bounce, spring, or stagger on data views

---

## Component specs

### Sidebar nav

```tsx
// Left sidebar — white surface, right border
<aside className="w-[200px] bg-[var(--ds-surface)] border-r border-[var(--ds-border)]
                  h-screen flex flex-col py-4">

  {/* Section label */}
  <div className="px-3 mb-1 text-[9px] font-semibold tracking-widest text-[var(--ds-text-xmuted)] uppercase">
    Today
  </div>

  {/* Nav item — inactive */}
  <button className="flex items-center gap-2 px-3 py-2 mx-1 rounded-[var(--ds-radius)]
                     text-[13px] text-[var(--ds-text-muted)] font-[family-name:var(--ds-font-body)]
                     hover:bg-[var(--ds-surface-2)] transition-colors duration-[150ms]
                     text-left w-[calc(100%-8px)]">
    Chat title…
  </button>

  {/* Nav item — active */}
  <button className="flex items-center gap-2 px-3 py-2 mx-1 rounded-[var(--ds-radius)]
                     text-[13px] text-[var(--ds-text)] font-medium border-l-2 border-[var(--ds-accent)]
                     bg-[var(--ds-accent-dim)] font-[family-name:var(--ds-font-body)]
                     text-left w-[calc(100%-8px)]">
    Active chat title
  </button>
</aside>
```

### KPI metric card

```tsx
<div className="bg-[var(--ds-surface)] border border-[var(--ds-border)]
                rounded-[var(--ds-radius-lg)] p-4 shadow-[var(--ds-shadow-sm)]">
  <div className="text-[11px] font-medium text-[var(--ds-text-muted)]
                  font-[family-name:var(--ds-font-body)] mb-1">
    Total Lost ($)
  </div>
  <div className="text-[28px] font-bold text-[var(--ds-text)]
                  font-[family-name:var(--ds-font-display)] tabular-nums leading-none">
    88,728.48
  </div>
  <div className="text-[11px] text-[var(--ds-text-xmuted)] mt-1">
    vs last period
  </div>
</div>
```

### Button

```tsx
// Primary — teal accent
<button className="px-4 py-2 bg-[var(--ds-accent)] text-white text-[13px] font-medium
                   font-[family-name:var(--ds-font-body)]
                   rounded-[var(--ds-radius)]
                   hover:bg-[var(--ds-accent-hover)]
                   transition-colors duration-[150ms]">
  New Session
</button>

// Secondary / ghost
<button className="px-4 py-2 border border-[var(--ds-border-strong)] text-[var(--ds-text)]
                   text-[13px] font-medium font-[family-name:var(--ds-font-body)]
                   rounded-[var(--ds-radius)] bg-[var(--ds-surface)]
                   hover:bg-[var(--ds-surface-2)]
                   transition-colors duration-[150ms]">
  Export
</button>

// Sign-in (dark) — used on login page only
<button className="w-full py-2.5 bg-[var(--ds-text)] text-white text-[13px] font-medium
                   font-[family-name:var(--ds-font-body)]
                   rounded-[var(--ds-radius)]
                   hover:bg-[#1F2937]
                   transition-colors duration-[150ms]">
  Sign in
</button>
```

### Input

```tsx
<input className="w-full px-4 py-2.5 bg-[var(--ds-surface)] border border-[var(--ds-border)]
                  text-[13px] text-[var(--ds-text)] font-[family-name:var(--ds-font-body)]
                  placeholder:text-[var(--ds-text-xmuted)]
                  rounded-[var(--ds-radius)]
                  focus:outline-none focus:border-[var(--ds-accent)]
                  focus:ring-2 focus:ring-[var(--ds-accent-dim)]
                  transition-all duration-[150ms]" />
```

### Chat — user message bubble (dark teal pill)

```tsx
<div className="flex justify-end mb-3">
  <div className="max-w-[70%] px-4 py-2.5 bg-[var(--ds-accent-dark)] text-white
                  text-[13px] leading-relaxed font-[family-name:var(--ds-font-body)]
                  rounded-[var(--ds-radius-xl)] rounded-tr-[var(--ds-radius)]">
    {userMessage}
  </div>
</div>
```

### Chat — agent response card

```tsx
<div className="mb-4 bg-[var(--ds-surface)] border border-[var(--ds-border)]
                rounded-[var(--ds-radius-lg)] p-4 shadow-[var(--ds-shadow-sm)]">
  <p className="text-[13px] text-[var(--ds-text)] leading-relaxed
                font-[family-name:var(--ds-font-body)]">
    {agentResponse}
  </p>
  <div className="flex gap-3 mt-3">
    <button className="text-[var(--ds-text-xmuted)] hover:text-[var(--ds-text)] transition-colors">
      {/* thumbs up */}
    </button>
    <button className="text-[var(--ds-text-xmuted)] hover:text-[var(--ds-text)] transition-colors">
      {/* thumbs down */}
    </button>
  </div>
</div>
```

### Chat input bar

```tsx
<div className="flex items-center gap-2 px-3 py-2
                border border-[var(--ds-border)] rounded-[var(--ds-radius-xl)]
                bg-[var(--ds-surface)] shadow-[var(--ds-shadow-sm)]">
  <button className="p-1.5 text-[var(--ds-text-xmuted)] hover:text-[var(--ds-text)]
                     transition-colors">
    {/* attachment icon */}
  </button>
  <input className="flex-1 text-[13px] text-[var(--ds-text)] bg-transparent outline-none
                    placeholder:text-[var(--ds-text-xmuted)]
                    font-[family-name:var(--ds-font-body)]"
         placeholder="Ask about your data…" />
  <button className="p-1.5 text-[var(--ds-text-xmuted)] hover:text-[var(--ds-text)]
                     transition-colors">
    {/* mic icon */}
  </button>
  <button className="w-8 h-8 rounded-full bg-[var(--ds-accent)] flex items-center justify-center
                     hover:bg-[var(--ds-accent-hover)] transition-colors duration-[150ms]">
    {/* send icon — white */}
  </button>
</div>
```

### Dot-grid chat background

```css
/* Apply to the chat area container */
.chat-bg {
  background-color: var(--ds-bg);
  background-image: radial-gradient(circle, var(--ds-border) 1px, transparent 1px);
  background-size: 20px 20px;
}
```

### AI badge (header)

```tsx
<span className="px-1.5 py-0.5 text-[9px] font-semibold tracking-wider
                 bg-[var(--ds-accent)] text-white rounded-[var(--ds-radius)]">
  AI
</span>
```

### User avatar (initials)

```tsx
<div className="w-8 h-8 rounded-full bg-[var(--ds-accent)] flex items-center justify-center">
  <span className="text-[11px] font-semibold text-white">DC</span>
</div>
```

---

## What to avoid

- No dark mode — this is a light-mode-only design system
- No gradients or decorative background fills
- No warm tones — the palette is cool (white, gray, teal) throughout
- No more than one accent color — don't introduce secondary colors for data series
  beyond the chart library's defaults
- No heavy shadows — keep shadows subtle (`--ds-shadow-sm` for cards)
- No pill buttons except the send button and the user chat bubble
- No skeleton loaders with shimmer — use opacity fade-in (150ms)
- No border-radius beyond 10px on cards — this is professional, not consumer
- Don't use `--ds-accent-dark` anywhere except the user message bubble
