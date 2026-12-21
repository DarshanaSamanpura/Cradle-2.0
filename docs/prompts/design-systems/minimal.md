# Design System: Minimal — "Calm & Focused"

> Load alongside `_base.md`.
> Aesthetic direction: Swiss editorial minimalism. Every element earns its place.
> The interface disappears; the content remains.

---

## Aesthetic intent

This is the design system for agents where the content is the hero — data-heavy tools, research assistants, writing companions, professional dashboards. It communicates trust and competence through restraint. Nothing decorative. Nothing redundant.

The one thing users remember: "It felt like it was made by someone who really knew what they were doing."

---

## Typography

```css
--ds-font-display: 'Instrument Serif', serif;     /* Google Fonts */
--ds-font-body:    'DM Sans', sans-serif;          /* Google Fonts */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet">
```

**Rules:**
- Display font (headings, agent name, key labels): Instrument Serif, italic variant for emphasis
- Body font: DM Sans weight 300 for large text, 400 for body, 500 for labels and buttons
- Never use bold (700+) — weight contrast comes from size, not weight
- Line-height: 1.6 for body, 1.1 for headings
- Letter-spacing: -0.02em for headings ≥24px, 0.04em for uppercase labels

---

## Palette

```css
--ds-bg:           #FAFAFA;    /* near-white, not harsh white */
--ds-surface:      #FFFFFF;    /* card / panel surface */
--ds-border:       #E8E8E8;    /* 1px lines only */
--ds-text:         #111111;    /* primary text */
--ds-text-muted:   #888888;    /* secondary text, placeholders */
--ds-accent:       #111111;    /* yes — black is the accent */
--ds-accent-hover: #333333;
--ds-error:        #C0392B;
--ds-success:      #27AE60;
```

**Rules:**
- No color used for decoration — only for status (error, success) and the single accent
- The accent is near-black — colour hierarchy comes from opacity, not hue
- Dark mode: flip `--ds-bg` to `#0F0F0F`, `--ds-surface` to `#1A1A1A`, `--ds-border` to `#2A2A2A`, `--ds-text` to `#F0F0F0`

---

## Shape & spacing

```css
--ds-radius:    2px;     /* almost square — minimal doesn't round things */
--ds-radius-lg: 4px;
--ds-radius-xl: 6px;
```

**Spacing rhythm:** 4px base unit. Use 8, 12, 16, 24, 32, 48, 64px. Never odd numbers. Never "approximately 20px."

---

## Motion

```css
--ds-duration: 150ms;
--ds-easing:   ease-out;
```

**Rules:**
- Fade only — no scale, no slide, no bounce
- One entry animation per page load: `opacity 0 → 1` over 200ms with 50ms stagger on list items
- Hover: colour/border transition at 150ms — nothing else moves
- No scroll-triggered animations
- No looping animations

```css
/* The only allowed keyframe */
@keyframes ds-fade-in {
  from { opacity: 0; transform: translateY(4px); }
  to   { opacity: 1; transform: translateY(0); }
}
```

---

## Component specs

### Button

```tsx
// Primary
<button className="px-4 py-2 bg-[var(--ds-accent)] text-white text-sm font-medium tracking-wide
                   hover:bg-[var(--ds-accent-hover)] transition-colors duration-[150ms]
                   rounded-[var(--ds-radius)] disabled:opacity-40">
  Label
</button>

// Ghost (secondary)
<button className="px-4 py-2 border border-[var(--ds-border)] text-[var(--ds-text)] text-sm font-medium
                   hover:border-[var(--ds-text)] transition-colors duration-[150ms]
                   rounded-[var(--ds-radius)] disabled:opacity-40">
  Label
</button>
```

### Input

```tsx
<input className="w-full px-3 py-2 bg-[var(--ds-surface)] border border-[var(--ds-border)]
                  text-sm text-[var(--ds-text)] placeholder:text-[var(--ds-text-muted)]
                  focus:outline-none focus:border-[var(--ds-text)]
                  transition-colors duration-[150ms] rounded-[var(--ds-radius)]" />
```

### Card

```tsx
<div className="bg-[var(--ds-surface)] border border-[var(--ds-border)]
                rounded-[var(--ds-radius-lg)] p-6">
  {/* No shadow — border is the boundary */}
</div>
```

### Chat message (agent)

```tsx
<div className="max-w-[72ch] py-3 border-b border-[var(--ds-border)] last:border-0">
  <span className="text-xs font-medium tracking-widest uppercase text-[var(--ds-text-muted)] block mb-1">
    Agent
  </span>
  <p className="text-sm leading-relaxed text-[var(--ds-text)]">{content}</p>
</div>
```

---

## What to avoid

- No shadows (not even `shadow-sm`)
- No coloured backgrounds on cards
- No emoji in UI text
- No uppercase headings longer than 4 words
- No decorative separators (hr tags etc.) — use whitespace instead
- No hover background fills on buttons — border or colour change only
