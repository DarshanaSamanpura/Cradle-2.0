# Design System: Bold — "High-energy & Confident"

> Load alongside `_base.md`.
> Aesthetic direction: Neo-brutalist confidence. Strong typographic hierarchy. Zero apology.
> The interface makes a statement before a single word is read.

---

## Aesthetic intent

This is the design system for agents with a strong voice — creative tools, productivity powerhouses, developer utilities, fintech dashboards, gaming companions. It communicates competence, speed, and personality. The interface is not neutral; it has opinions.

The one thing users remember: "It felt like a tool built by people who are genuinely excited about what they made."

---

## Typography

```css
--ds-font-display: 'Syne', sans-serif;        /* Google Fonts — geometric, assertive */
--ds-font-body:    'JetBrains Mono', monospace; /* Google Fonts — technical precision */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@700;800&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
```

**Rules:**
- Display: Syne 800 for all headings, agent name, and hero text — always uppercase for headings
- Body: JetBrains Mono 400 — monospace gives a technical, precise feel; 500 for labels and buttons
- Line-height: 1.1 for headings (tight, assertive), 1.65 for body (readable at speed)
- Letter-spacing: 0.08em on uppercase headings, 0.02em on body mono
- Heading size contrast is dramatic: if body is 14px, a heading can be 48px — no gradual scaling

---

## Palette

Two flavour options — pick one and commit:

### Option A: Dark mode (recommended)
```css
--ds-bg:           #0A0A0A;    /* near-black */
--ds-surface:      #141414;    /* card surface */
--ds-border:       #2A2A2A;    /* subtle dark border */
--ds-text:         #F0F0F0;    /* off-white */
--ds-text-muted:   #666666;
--ds-accent:       #C8FF00;    /* electric lime — the one colour that screams */
--ds-accent-hover: #B0E600;
--ds-accent-fg:    #0A0A0A;    /* text on accent bg */
--ds-error:        #FF3B30;
--ds-success:      #30D158;
```

### Option B: Light mode
```css
--ds-bg:           #F5F5F0;    /* warm white */
--ds-surface:      #FFFFFF;
--ds-border:       #111111;    /* dark borders — brutalist */
--ds-text:         #0A0A0A;
--ds-text-muted:   #555555;
--ds-accent:       #0066FF;    /* electric blue */
--ds-accent-hover: #0052CC;
--ds-accent-fg:    #FFFFFF;
--ds-error:        #FF3B30;
--ds-success:      #34C759;
```

**Rules:**
- One accent colour, maximum. It should be jarring next to the background — that's intentional.
- Dark borders on light mode give the brutalist structure (2-3px, hard lines)
- Never soften the accent with tints/shades in interactive elements — use it full-strength

---

## Shape & spacing

```css
--ds-radius:    0px;     /* square. No rounding. This is a design choice. */
--ds-radius-lg: 2px;     /* the maximum rounding ever used */
--ds-radius-xl: 4px;
```

**Spacing rhythm:** Dense. 4px base. Favour tighter padding than you think (8, 12, 16px) — let the typography breathe, not the containers. The content feels important because the space is earned.

**Borders:** Use `border-2` (2px) as default border width. This is not a typo.

**Shadow:**
```css
/* Brutalist offset shadow — used on key interactive elements */
--ds-shadow-brutalist: 3px 3px 0px var(--ds-text);
--ds-shadow-brutalist-hover: 5px 5px 0px var(--ds-text);
```

---

## Motion

```css
--ds-duration: 100ms;    /* fast — confident things don't linger */
--ds-easing:   ease-in;
```

**Rules:**
- Speed is the statement — transitions are snap-fast, not smooth
- Hover: border flash + offset shadow shift (the card "lifts" by moving its shadow, not itself)
- Button press: `translate(2px, 2px)` + shadow reduction — the offset shadow collapses on click
- Page entry: no fade — elements appear instantly or slide in hard from left (100ms, no easing)
- Accent element can pulse: a slow `0.8s ease-in-out` border-glow is the one allowed indulgence

```css
@keyframes ds-slide-in {
  from { transform: translateX(-8px); opacity: 0; }
  to   { transform: translateX(0);    opacity: 1; }
}

@keyframes ds-accent-pulse {
  0%, 100% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--ds-accent) 40%, transparent); }
  50%       { box-shadow: 0 0 0 6px transparent; }
}
```

---

## Component specs

### Button

```tsx
// Primary — brutalist offset shadow
<button className="px-4 py-2 bg-[var(--ds-accent)] text-[var(--ds-accent-fg)]
                   text-sm font-medium tracking-wider uppercase
                   border-2 border-[var(--ds-text)]
                   shadow-[3px_3px_0px_var(--ds-text)]
                   hover:shadow-[5px_5px_0px_var(--ds-text)]
                   active:translate-x-[2px] active:translate-y-[2px] active:shadow-none
                   transition-all duration-[100ms]
                   disabled:opacity-40 disabled:cursor-not-allowed">
  LABEL
</button>

// Ghost (secondary)
<button className="px-4 py-2 bg-transparent text-[var(--ds-text)]
                   text-sm font-medium tracking-wider uppercase
                   border-2 border-[var(--ds-border)]
                   hover:border-[var(--ds-accent)] hover:text-[var(--ds-accent)]
                   transition-all duration-[100ms]">
  LABEL
</button>
```

### Input

```tsx
<input className="w-full px-3 py-2 bg-[var(--ds-surface)]
                  border-2 border-[var(--ds-border)]
                  text-sm font-[family-name:var(--ds-font-body)] text-[var(--ds-text)]
                  placeholder:text-[var(--ds-text-muted)]
                  focus:outline-none focus:border-[var(--ds-accent)]
                  transition-colors duration-[100ms]" />
```

### Card

```tsx
<div className="bg-[var(--ds-surface)] border-2 border-[var(--ds-border)] p-4
                shadow-[3px_3px_0px_var(--ds-border)]
                hover:shadow-[5px_5px_0px_var(--ds-accent)]
                hover:border-[var(--ds-accent)]
                transition-all duration-[100ms]">
  {/* Hard edges, hover brings accent border */}
</div>
```

### Chat message (agent)

```tsx
<div className="border-l-4 border-[var(--ds-accent)] pl-4 py-2 mb-4">
  <span className="text-xs font-medium tracking-widest uppercase text-[var(--ds-accent)] block mb-1">
    AGENT //
  </span>
  <p className="text-sm leading-relaxed font-[family-name:var(--ds-font-body)] text-[var(--ds-text)]">
    {content}
  </p>
</div>
```

---

## What to avoid

- No rounded corners beyond 4px — ever
- No soft shadows (box-shadow with blur) — use the offset brutalist shadow or nothing
- No pastel colours or tints — the accent is always full-strength
- No gentle transitions — snap or don't move at all
- No decorative illustrations or stock images — the typography IS the decoration
- No lowercase labels on buttons — uppercase only in the bold system
