# Design System: Cinematic Dark — "Premium & Dramatic"

> Load alongside `_base.md`.
> Aesthetic direction: Film-grade dark, oversized type, gold accent. RunwayML,
> ElevenLabs, NVIDIA, Ferrari. The interface makes a statement before
> the user reads a single word.

---

## Aesthetic intent

For high-end AI tools, creative platforms, premium productivity apps, and agents
with a strong brand identity. The experience should feel like opening a luxury product.
Generous negative space, typographic drama, and intentional restraint — nothing
decorative that doesn't serve the composition. The darkness isn't edgy; it's filmic.

The one thing users remember: "It looked like a film poster. I wasn't expecting that
from a chat interface."

---

## Typography

```css
--ds-font-display: 'Bebas Neue', sans-serif;   /* Google Fonts — condensed, cinematic, uppercase */
--ds-font-body:    'Barlow', sans-serif;        /* Google Fonts — clean, legible on dark */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Barlow:wght@300;400;500&display=swap" rel="stylesheet">
```

**Rules:**
- Display: Bebas Neue — always uppercase (it only has capitals), always large (36px minimum)
- Body: Barlow 300 for descriptive text, 400 for body, 500 for labels
- The contrast between Bebas Neue and Barlow is the typographic statement
- Never use Bebas Neue below 28px — it loses its cinematic quality at small sizes
- Line-height: 1.0 for Bebas Neue headings (tight — no gap between lines), 1.65 for body
- Letter-spacing: 0.04em on Bebas Neue — slight open tracking amplifies the drama
- Body text: sentence case. Labels: ALL CAPS Barlow 500 at 11px with 0.10em tracking

---

## Palette

```css
--ds-bg:           #080808;    /* near-black — warmer than pure black */
--ds-surface:      #0F0F0F;    /* card surface */
--ds-surface-2:    #181818;    /* elevated / hover state */
--ds-border:       #1E1E1E;    /* very subtle — almost invisible */
--ds-border-strong:#2E2E2E;    /* used sparingly for separators */
--ds-text:         #F2F0EB;    /* warm off-white — not harsh */
--ds-text-muted:   #5A5A5A;    /* secondary labels */
--ds-accent:       #C9A84C;    /* gold — film, luxury, precision */
--ds-accent-hover: #B8953E;
--ds-accent-light: rgba(201, 168, 76, 0.12);
--ds-error:        #E53E3E;
--ds-success:      #48BB78;
```

**Grain overlay (apply to page root):**
```css
body::before {
  content: '';
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 9999;
  opacity: 0.025;
  background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 200 200' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
  background-repeat: repeat;
  background-size: 128px 128px;
}
```

**Rules:**
- Gold accent used ONLY on the most important interactive element per screen — not scattered
- No other colours except status colours (error/success) — the restraint is everything
- Backgrounds are near-black but not identical — the surface/surface-2 distinction creates depth

---

## Shape & spacing

```css
--ds-radius:    0px;     /* cinematic = square. No softening. */
--ds-radius-lg: 2px;     /* the absolute maximum used anywhere */
```

**Spacing:** Dramatic. Bebas Neue headings need room. Use 48–64px section gaps.
Cards use 28px internal padding. The empty space is compositional, not wasted.

**Shadow:** No blur shadows. Use subtle border instead:
```css
--ds-shadow: none;    /* cinematic surfaces don't float */
```

The depth comes from the layered background tones (#080808 → #0F0F0F → #181818),
not from drop shadows.

---

## Motion

```css
--ds-duration: 200ms;
--ds-easing:   ease-out;
```

**Rules:**
- Page entry: elements fade upward (0 → 1, translateY 6px → 0) with 100ms stagger
  between elements — like a cinematic title sequence
- Hover: very subtle brightness increase on surfaces (filter: brightness(1.08)) — no scale
- Gold accent elements: a slow breath animation (opacity 0.85 → 1.0, 2s ease-in-out infinite)
  on the primary CTA — film-like, not bouncy
- No scale transforms, no slide-in from sides, no spring

```css
@keyframes ds-title-reveal {
  from { opacity: 0; transform: translateY(6px); }
  to   { opacity: 1; transform: translateY(0); }
}

@keyframes ds-gold-breathe {
  0%, 100% { opacity: 0.85; }
  50%       { opacity: 1; }
}
```

---

## Component specs

### Button

```tsx
// Primary — gold, uppercase, square
<button className="px-6 py-3 bg-[var(--ds-accent)] text-[#080808]
                   text-xs font-bold font-[family-name:var(--ds-font-body)]
                   tracking-[0.12em] uppercase
                   hover:bg-[var(--ds-accent-hover)]
                   transition-colors duration-[200ms] ease-out
                   disabled:opacity-40">
  CONTINUE
</button>

// Ghost — border only
<button className="px-6 py-3 border border-[var(--ds-border-strong)] text-[var(--ds-text-muted)]
                   text-xs font-medium font-[family-name:var(--ds-font-body)]
                   tracking-[0.10em] uppercase
                   hover:border-[var(--ds-text)] hover:text-[var(--ds-text)]
                   transition-colors duration-[200ms] ease-out">
  CANCEL
</button>
```

### Input

```tsx
<input className="w-full px-4 py-3 bg-[var(--ds-surface-2)]
                  border-b border-[var(--ds-border-strong)]
                  text-sm text-[var(--ds-text)] font-[family-name:var(--ds-font-body)]
                  font-light placeholder:text-[var(--ds-text-muted)]
                  outline-none
                  focus:border-b-[var(--ds-accent)]
                  transition-colors duration-[200ms]" />
```

Note: bottom-border-only input (no box, no rounding) — very cinematic.

### Card

```tsx
<div className="bg-[var(--ds-surface)] border border-[var(--ds-border)] p-7">
  {/* Square. No radius. Depth comes from the tone difference alone. */}
</div>
```

### Agent name (hero element — this system's signature)

```tsx
<h1 className="font-[family-name:var(--ds-font-display)]
               text-[clamp(48px,8vw,96px)] leading-none
               tracking-[0.04em] text-[var(--ds-text)]">
  AGENT NAME
</h1>
<div className="w-12 h-px bg-[var(--ds-accent)] mt-3 mb-6" />
```

### Chat message (agent)

```tsx
<div className="mb-6">
  <span className="text-[10px] font-medium tracking-[0.14em] uppercase
                   text-[var(--ds-accent)] font-[family-name:var(--ds-font-body)] block mb-2">
    Agent
  </span>
  <p className="text-sm leading-[1.7] font-light text-[var(--ds-text)]
                font-[family-name:var(--ds-font-body)] max-w-[65ch]">
    {content}
  </p>
</div>
```

---

## What to avoid

- No rounded corners beyond 2px — ever
- No bright accent colours (blue, red, green) — the gold is the only colour allowed
- No body copy in Bebas Neue — it's display only
- No coloured backgrounds on cards — only the surface tone hierarchy
- No heavy drop shadows — depth through tonal layering only
- No decorative icons or illustrations — typography IS the decoration
- No light mode — this system only works in the dark
- No playful or bouncy motion — the pace is deliberate and controlled
