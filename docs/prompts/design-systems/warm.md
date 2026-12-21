# Design System: Warm — "Warm & Friendly"

> Load alongside `_base.md`.
> Aesthetic direction: Humanist editorial warmth. Feels like a trusted colleague, not a corporate tool.
> Tactile, approachable, and alive — but never childish.

---

## Aesthetic intent

This is the design system for agents that work alongside people daily — personal assistants, wellness companions, coaching tools, family-oriented apps, HR tools, onboarding flows. It communicates warmth, presence, and care. Rounded without being bubbly. Colourful without being garish.

The one thing users remember: "It felt like talking to someone who was genuinely there."

---

## Typography

```css
--ds-font-display: 'Fraunces', serif;         /* Google Fonts — variable, soft optical size */
--ds-font-body:    'Plus Jakarta Sans', sans-serif;  /* Google Fonts */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,300;0,9..144,600;1,9..144,300&family=Plus+Jakarta+Sans:wght@400;500;600&display=swap" rel="stylesheet">
```

**Rules:**
- Display: Fraunces italic 300 for headings, upright 600 for the agent's name/brand mark
- Body: Plus Jakarta Sans 400 for prose, 500 for labels, 600 for buttons
- Line-height: 1.7 for body (breathing room feels warm), 1.2 for headings
- Letter-spacing: 0 everywhere — no uppercase tracking, no condensed spacing
- Avoid ALL CAPS in body text — use sentence case throughout

---

## Palette

```css
--ds-bg:           #FDF8F0;    /* warm parchment — the defining warmth */
--ds-surface:      #FFFFFF;    /* clean white for cards */
--ds-border:       #EAD9C4;    /* warm tan border */
--ds-text:         #2C1A0E;    /* deep warm brown, not harsh black */
--ds-text-muted:   #9A7E66;    /* muted terracotta */
--ds-accent:       #C1440E;    /* terracotta — confident but warm */
--ds-accent-hover: #9E3509;
--ds-accent-light: #FDE8DC;    /* light tint for badges, highlights */
--ds-secondary:    #4A7C59;    /* sage green — secondary actions */
--ds-error:        #B91C1C;
--ds-success:      #4A7C59;    /* same as secondary — intentional */
```

**Rules:**
- Warm background is not optional — it's what makes everything else feel warm
- Terracotta accent used for primary CTA, active states, focus rings
- Sage secondary for constructive/positive actions (save, confirm, done)
- Avoid cold grays — always use the warm tan border colour

---

## Shape & spacing

```css
--ds-radius:    8px;      /* noticeably rounded, not aggressive */
--ds-radius-lg: 16px;
--ds-radius-xl: 24px;
--ds-radius-pill: 9999px; /* for tags and badges */
```

**Spacing rhythm:** 4px base unit. Prefer generous padding: 16, 20, 24, 32, 48px. Cards need breathing room (padding ≥ 24px). Never feel cramped.

**Shadow** — shadows are allowed and encouraged; they add depth and warmth:
```css
--ds-shadow-sm: 0 1px 3px rgba(44, 26, 14, 0.08);
--ds-shadow:    0 4px 12px rgba(44, 26, 14, 0.10);
--ds-shadow-lg: 0 8px 24px rgba(44, 26, 14, 0.12);
```

---

## Motion

```css
--ds-duration: 220ms;
--ds-easing:   cubic-bezier(0.34, 1.56, 0.64, 1);  /* gentle spring */
```

**Rules:**
- Buttons: subtle scale on press (`scale(0.97)`) + shadow reduction — feels tactile
- Cards: lift on hover (`translateY(-2px)` + shadow increase) — feels alive
- Page entry: staggered fade-up with 60ms delay per element
- Focus rings: `outline: 3px solid var(--ds-accent)` with `outline-offset: 3px` — warm and visible
- Input focus: border colour transitions to accent + faint warm glow

```css
@keyframes ds-fade-up {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}

@keyframes ds-pop-in {
  from { opacity: 0; transform: scale(0.95); }
  to   { opacity: 1; transform: scale(1); }
}
```

---

## Component specs

### Button

```tsx
// Primary
<button className="px-5 py-2.5 bg-[var(--ds-accent)] text-white text-sm font-semibold
                   rounded-[var(--ds-radius)] shadow-[var(--ds-shadow-sm)]
                   hover:bg-[var(--ds-accent-hover)] hover:shadow-[var(--ds-shadow)]
                   active:scale-[0.97] transition-all duration-[220ms]
                   disabled:opacity-50 disabled:cursor-not-allowed">
  Label
</button>

// Secondary
<button className="px-5 py-2.5 bg-[var(--ds-accent-light)] text-[var(--ds-accent)] text-sm font-semibold
                   rounded-[var(--ds-radius)] hover:brightness-95
                   active:scale-[0.97] transition-all duration-[220ms]">
  Label
</button>
```

### Input

```tsx
<input className="w-full px-4 py-3 bg-white border-2 border-[var(--ds-border)]
                  text-sm text-[var(--ds-text)] placeholder:text-[var(--ds-text-muted)]
                  rounded-[var(--ds-radius)]
                  focus:outline-none focus:border-[var(--ds-accent)]
                  transition-colors duration-[220ms]" />
```

### Card

```tsx
<div className="bg-[var(--ds-surface)] border border-[var(--ds-border)]
                rounded-[var(--ds-radius-lg)] p-6
                shadow-[var(--ds-shadow-sm)] hover:shadow-[var(--ds-shadow)]
                hover:-translate-y-0.5 transition-all duration-[220ms]">
  {/* Warm card with life on hover */}
</div>
```

### Chat message (agent)

```tsx
<div className="flex gap-3 max-w-[75ch]">
  <div className="w-8 h-8 rounded-full bg-[var(--ds-accent-light)] flex-shrink-0
                  flex items-center justify-center">
    <span className="text-[var(--ds-accent)] text-xs font-bold">AI</span>
  </div>
  <div className="bg-white border border-[var(--ds-border)] rounded-[var(--ds-radius-lg)]
                  rounded-tl-[4px] px-4 py-3 shadow-[var(--ds-shadow-sm)]">
    <p className="text-sm leading-relaxed text-[var(--ds-text)]">{content}</p>
  </div>
</div>
```

---

## What to avoid

- No cold or neon colours — every colour should feel like it belongs in a warm room
- No sharp (0px radius) corners anywhere
- No heavy black (`#000000`) — use the warm brown text colour
- No dense information layouts — breathing room is part of warmth
- No monospace fonts in the UI (only in code blocks)
- No aggressive hover states — everything should feel gentle, not reactive
