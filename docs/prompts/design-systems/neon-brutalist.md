# Design System: Neon Brutalist — "Raw & Unapologetic"

> Load alongside `_base.md`.
> Aesthetic direction: White base, black borders, one screaming accent colour.
> The Verge, PlayStation, Pitchfork, Bugatti. The interface has strong opinions
> and zero desire to soften them.

---

## Aesthetic intent

Distinct from `bold.md` (which is terminal-core / dark background): this is editorial
brutalism on a white or light base. Think magazine layout meets web design — oversized
type, thick borders, deliberate visual tension, and exactly ONE colour that screams.
For agents with strong brand identity, media-adjacent products, creative tools, or
any context where the developer wants the interface to be an aesthetic statement in itself.

The one thing users remember: "That red. I've never seen a chat interface use that red."

---

## Typography

```css
--ds-font-display: 'Anton', sans-serif;      /* Google Fonts — compressed, loud, impactful */
--ds-font-body:    'Space Mono', monospace;  /* Google Fonts — technical, editorial edge */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Space+Mono:wght@400;700&display=swap" rel="stylesheet">
```

**Rules:**
- Display: Anton at any size — always uppercase (Anton is designed for it), tracking 0
- Body: Space Mono 400 at 12–14px — monospace precision + editorial credibility
- No mixing: every heading is Anton, every body element is Space Mono
- Size contrast is extreme: if body is 13px, a heading can be 72px
- Line-height: 0.95 for Anton headings (tighter than tight — compressed is the aesthetic),
  1.6 for Space Mono body
- Labels: Space Mono 700 at 10px, 0.08em tracking, uppercase

---

## Palette

Choose ONE screaming accent. The rest is black and white:

### Option A — The Verge Red (editorial, media)
```css
--ds-bg:           #FFFFFF;
--ds-surface:      #FFFFFF;
--ds-surface-alt:  #F5F5F5;   /* for alternating rows or secondary panels */
--ds-border:       #000000;   /* black — 3px minimum */
--ds-text:         #000000;
--ds-text-muted:   #555555;
--ds-accent:       #FF0040;   /* THE red. Only colour on the page. */
--ds-accent-hover: #E0003A;
--ds-accent-fg:    #FFFFFF;   /* text on accent bg */
```

### Option B — PlayStation Blue
```css
--ds-accent:       #003791;
--ds-accent-hover: #002870;
--ds-accent-fg:    #FFFFFF;
```

### Option C — Toxic Yellow (streetwear, gaming)
```css
--ds-bg:           #0A0A0A;   /* dark variant — white-border-on-dark */
--ds-surface:      #0A0A0A;
--ds-border:       #FFFFFF;   /* white borders on dark */
--ds-text:         #FFFFFF;
--ds-text-muted:   #888888;
--ds-accent:       #FFFF00;   /* pure yellow */
--ds-accent-fg:    #000000;
```

**Use Option A (red) as default.**

**Rules:**
- ONE accent colour, used MAX on 2 elements per page (primary button + 1 highlight)
- All borders are black (or white on dark), 3px minimum — the border IS the structure
- No intermediate grays in borders — either full black or not there
- Never use the accent for body text or backgrounds — it must be precious

---

## Shape & spacing

```css
--ds-radius:    0px;    /* zero. always. non-negotiable. */
--ds-radius-lg: 0px;    /* also zero. */
```

**Borders:** Default `3px solid var(--ds-border)` on all interactive elements.
Cards and panels use `2px solid var(--ds-border)`.

**Spacing:** Dense-to-moderate. Content should feel packed but not crowded —
the thick borders provide visual breathing room by themselves. Section gaps: 32px.
Card padding: 20px.

**Offset shadow (the signature element):**
```css
--ds-shadow-offset:       4px 4px 0 var(--ds-border);
--ds-shadow-offset-hover: 6px 6px 0 var(--ds-border);
--ds-shadow-accent:       4px 4px 0 var(--ds-accent);
```

---

## Motion

```css
--ds-duration: 80ms;     /* snap — no lingering */
--ds-easing:   ease-in;
```

**Rules:**
- Nothing slides or fades — elements snap into existence
- Hover: offset shadow changes (80ms) — the card appears to "step forward"
- Click: offset shadow collapses to 0 + translate(3px, 3px) — satisfying physical response
- The accent button: accent shadow (not black shadow) — it glows before you press
- No page-entry animations — the content is just there

```css
/* No keyframes needed — everything is instant state changes */
/* The only exception: accent pulse on primary CTA */
@keyframes ds-accent-signal {
  0%, 100% { box-shadow: var(--ds-shadow-accent); }
  50%       { box-shadow: 7px 7px 0 var(--ds-accent); }
}
```

---

## Component specs

### Button

```tsx
// Primary — accent, offset shadow, uppercase Anton
<button className="px-5 py-2.5 bg-[var(--ds-accent)] text-[var(--ds-accent-fg)]
                   font-[family-name:var(--ds-font-display)] text-base tracking-[0.01em]
                   uppercase border-3 border-[var(--ds-border)]
                   shadow-[4px_4px_0_var(--ds-border)]
                   hover:shadow-[6px_6px_0_var(--ds-border)]
                   active:translate-x-[3px] active:translate-y-[3px] active:shadow-none
                   transition-all duration-[80ms] ease-in
                   disabled:opacity-40">
  ACTION
</button>

// Ghost — black border, accent on hover
<button className="px-5 py-2.5 bg-transparent text-[var(--ds-text)]
                   font-[family-name:var(--ds-font-body)] text-xs font-bold uppercase
                   tracking-[0.08em] border-3 border-[var(--ds-border)]
                   shadow-[4px_4px_0_var(--ds-border)]
                   hover:bg-[var(--ds-accent)] hover:text-[var(--ds-accent-fg)]
                   hover:border-[var(--ds-accent)] hover:shadow-[4px_4px_0_var(--ds-accent)]
                   active:translate-x-[3px] active:translate-y-[3px] active:shadow-none
                   transition-all duration-[80ms]">
  SECONDARY
</button>
```

### Input

```tsx
<input className="w-full px-4 py-2.5 bg-[var(--ds-surface-alt)]
                  border-3 border-[var(--ds-border)]
                  font-[family-name:var(--ds-font-body)] text-sm text-[var(--ds-text)]
                  placeholder:text-[var(--ds-text-muted)]
                  outline-none
                  focus:border-[var(--ds-accent)] focus:shadow-[3px_3px_0_var(--ds-accent)]
                  transition-all duration-[80ms]" />
```

### Card

```tsx
<div className="bg-[var(--ds-surface)] border-2 border-[var(--ds-border)] p-5
                shadow-[4px_4px_0_var(--ds-border)]
                hover:shadow-[6px_6px_0_var(--ds-border)]
                transition-all duration-[80ms]">
  {content}
</div>
```

### Chat message (agent)

```tsx
<div className="border-l-4 border-[var(--ds-accent)] pl-4 py-2 mb-5">
  <span className="font-[family-name:var(--ds-font-body)] text-[10px] font-bold
                   tracking-[0.12em] uppercase text-[var(--ds-accent)] block mb-1">
    AGENT //
  </span>
  <p className="font-[family-name:var(--ds-font-body)] text-[13px] leading-[1.6]
                text-[var(--ds-text)]">
    {content}
  </p>
</div>
```

---

## What to avoid

- No rounded corners — even `border-radius: 2px` is a compromise too far
- No soft shadows (blur-based) — only hard offset shadows
- No second accent colour — the single accent is precious; dilute it and you lose the effect
- No gentle transitions — things snap or don't move at all
- No body copy in Anton — it's a display font only
- No decorative backgrounds — the white surface and the black border are the design
- No animations that last longer than 150ms — this aesthetic is impatient
