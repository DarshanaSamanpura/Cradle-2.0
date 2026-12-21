# Design System: Glass — "Soft Futurism"

> Load alongside `_base.md`.
> Aesthetic direction: Frosted glass, translucency, soft gradients. Apple, Arc Browser,
> Airbnb, Spotify, Granola. Feels like looking through fog at something beautiful.
> The interface has depth without weight.

---

## Aesthetic intent

For agents that feel premium, calm, and of-the-moment — personal assistants, creative
tools, consumer-facing AI companions. It signals sophistication without severity.
The frosted surface makes the UI feel like it exists in physical space, not on a flat screen.
Light mode primarily; the effect works best against soft gradient backgrounds.

The one thing users remember: "It felt like it was designed by Apple. Or at least by
someone who really looked at what Apple does."

---

## Typography

```css
--ds-font-display: 'Outfit', sans-serif;   /* Google Fonts — geometric, friendly, modern */
--ds-font-body:    'Outfit', sans-serif;   /* Same family, different weights */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&display=swap" rel="stylesheet">
```

**Rules:**
- Single-family system (like Apple's SF Pro philosophy) — all weights of Outfit
- Display / hero: Outfit 700, generous size (28px+), normal letter-spacing
- Body: Outfit 400 at 14–15px; 300 for large descriptive text where lightness = elegance
- Labels: Outfit 500 at 12–13px — not uppercase, sentence case
- Never bold (700+) on body text — weight contrast is reserved for hierarchy
- Line-height: 1.65 body, 1.15 headings

---

## Palette

```css
/* Page background — always a soft gradient, not solid */
--ds-bg-from:      #EEF2FF;    /* soft lavender */
--ds-bg-to:        #F0FDF4;    /* soft mint */
/* Use as: background: linear-gradient(135deg, var(--ds-bg-from), var(--ds-bg-to)); */

/* Glass surface — the signature element */
--ds-surface:      rgba(255, 255, 255, 0.65);   /* frosted */
--ds-surface-strong: rgba(255, 255, 255, 0.85); /* more opaque for important cards */

/* Borders — always translucent */
--ds-border:       rgba(255, 255, 255, 0.50);
--ds-border-subtle:rgba(148, 163, 184, 0.20);

--ds-text:         #1E1B4B;    /* deep indigo-navy — not harsh black */
--ds-text-muted:   #6E7191;    /* muted blue-gray */
--ds-accent:       #6C63FF;    /* soft violet — Arc Browser energy */
--ds-accent-hover: #5A52E8;
--ds-accent-light: rgba(108, 99, 255, 0.12);
--ds-error:        #EF4444;
--ds-success:      #10B981;
```

**Rules:**
- The background MUST be a gradient — a solid background kills the glass effect
- Surface backgrounds use `rgba` so the gradient shows through
- `backdrop-filter: blur(12px) saturate(180%)` is mandatory on all cards
- Every border is translucent — no opaque border lines
- Shadows are always soft and layered (never a single hard shadow)

---

## Shape & spacing

```css
--ds-radius:    16px;     /* generously rounded */
--ds-radius-lg: 24px;
--ds-radius-xl: 32px;
--ds-radius-pill: 9999px;
```

**Spacing:** Breathing room is the point. Use generous padding (20–28px on cards).
Never feel cramped — glass surfaces need space around them to show the depth effect.

**Shadow stack (always use all three layers):**
```css
--ds-shadow-sm: 0 2px 8px rgba(108, 99, 255, 0.06),
                0 1px 2px rgba(0, 0, 0, 0.04);
--ds-shadow:    0 8px 24px rgba(108, 99, 255, 0.10),
                0 2px 8px rgba(0, 0, 0, 0.06),
                inset 0 1px 0 rgba(255, 255, 255, 0.6);
--ds-shadow-lg: 0 16px 48px rgba(108, 99, 255, 0.14),
                0 4px 16px rgba(0, 0, 0, 0.08),
                inset 0 1px 0 rgba(255, 255, 255, 0.7);
```

The `inset 0 1px 0 rgba(255,255,255,0.6)` is the light-catching top edge — signature glass detail.

---

## Motion

```css
--ds-duration: 300ms;
--ds-easing:   cubic-bezier(0.4, 0, 0.2, 1);   /* material ease — smooth and premium */
```

**Rules:**
- Slower than most systems — 300ms feels deliberate and calm
- Card entry: fade + scale from 0.96 to 1.0 — like something settling into place
- Hover: very subtle scale (1.01) + shadow increase — the card "floats" slightly
- Focus: accent ring that pulses once gently
- No bounce, no spring — glass things don't bounce
- Blur transition on surface reveal: `backdrop-filter` from `blur(0)` to `blur(12px)` over 300ms

```css
@keyframes ds-settle {
  from { opacity: 0; transform: scale(0.96) translateY(4px); }
  to   { opacity: 1; transform: scale(1)    translateY(0); }
}

@keyframes ds-float-in {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}
```

---

## Component specs

### Card (the core element — always glass)

```tsx
<div style={{
  background: 'rgba(255, 255, 255, 0.65)',
  backdropFilter: 'blur(12px) saturate(180%)',
  WebkitBackdropFilter: 'blur(12px) saturate(180%)',
  border: '1px solid rgba(255, 255, 255, 0.5)',
  borderRadius: 'var(--ds-radius-lg)',
  boxShadow: 'var(--ds-shadow)',
  padding: '24px',
}}>
  {content}
</div>
```

### Button

```tsx
// Primary
<button style={{
  background: 'var(--ds-accent)',
  color: 'white',
  border: 'none',
  borderRadius: 'var(--ds-radius-pill)',
  padding: '10px 22px',
  fontSize: '14px',
  fontWeight: 500,
  transition: 'all 300ms ease',
  boxShadow: '0 4px 12px rgba(108, 99, 255, 0.3)',
}}>
  Label
</button>

// Ghost (glass button)
<button style={{
  background: 'rgba(255, 255, 255, 0.5)',
  backdropFilter: 'blur(8px)',
  border: '1px solid rgba(255, 255, 255, 0.6)',
  borderRadius: 'var(--ds-radius-pill)',
  padding: '10px 22px',
  fontSize: '14px',
  fontWeight: 500,
  color: 'var(--ds-text)',
  transition: 'all 300ms ease',
}}>
  Label
</button>
```

### Input

```tsx
<input style={{
  width: '100%',
  padding: '12px 16px',
  background: 'rgba(255, 255, 255, 0.6)',
  backdropFilter: 'blur(8px)',
  border: '1px solid rgba(255, 255, 255, 0.5)',
  borderRadius: 'var(--ds-radius)',
  fontSize: '14px',
  color: 'var(--ds-text)',
  outline: 'none',
  transition: 'all 300ms ease',
  // on focus: border-color to var(--ds-accent), box-shadow: 0 0 0 3px var(--ds-accent-light)
}} />
```

### Chat message (agent)

```tsx
<div style={{
  display: 'flex',
  gap: '12px',
  maxWidth: '75ch',
}}>
  <div style={{
    width: '32px', height: '32px',
    borderRadius: '50%',
    background: 'linear-gradient(135deg, var(--ds-accent), #A78BFA)',
    flexShrink: 0,
    boxShadow: '0 2px 8px rgba(108, 99, 255, 0.3)',
  }} />
  <div style={{
    background: 'rgba(255, 255, 255, 0.65)',
    backdropFilter: 'blur(12px)',
    border: '1px solid rgba(255, 255, 255, 0.5)',
    borderRadius: 'var(--ds-radius-lg)',
    borderTopLeftRadius: '4px',
    padding: '12px 16px',
    boxShadow: 'var(--ds-shadow-sm)',
  }}>
    <p style={{ fontSize: '14px', lineHeight: 1.65, color: 'var(--ds-text)' }}>{content}</p>
  </div>
</div>
```

---

## What to avoid

- No opaque white cards — always `rgba` so the gradient bg shows through
- Never skip `backdrop-filter` — without it, the glass look collapses to just white
- No hard shadows — always the soft layered stack
- No flat coloured buttons — they shatter the glass world
- No dark mode (unless the dev specifically requests it — glass works better light)
- No tight spacing — breathing room IS the design
- No serif fonts — Outfit's geometric neutrality is what gives the glass effect room
- No full-opacity borders — all borders are translucent
