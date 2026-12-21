# Design System: Cult / Indie — "Literary & Considered"

> Load alongside `_base.md`.
> Aesthetic direction: Aged paper, deep crimson, all-serif. A24, Criterion Collection,
> Obsidian, ProPublica, The Philosopher's Magazine. The interface respects the reader.
> Typography is the design.

---

## Aesthetic intent

For agents with intellectual weight — research companions, writing tools, long-form
reading assistants, academic tools, knowledge management. The user is here to think,
not to be entertained. The interface gets out of the way. It signals seriousness,
care, and taste — the kind of taste that doesn't need to announce itself.

Closest cultural references: an independent film company's website. A literary journal.
A museum's digital catalogue. An academic publisher.

The one thing users remember: "It felt like a book. Like someone had thought about
every single typographic choice."

---

## Typography

```css
--ds-font-display: 'Lora', serif;   /* Google Fonts — humanist serif, variable, screen-optimised */
--ds-font-body:    'Lora', serif;   /* Same family — this system is unapologetically all-serif */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Lora:ital,wght@0,400;0,500;0,600;1,400;1,500&display=swap" rel="stylesheet">
```

**Rules:**
- All-serif: Lora at all weights and sizes — no sans-serif anywhere except code blocks
- Display headings: Lora italic 400 at 24–36px — the italic is the aesthetic
- Body: Lora regular 400 at 15–16px (slightly larger than most — long-form readability)
- Labels, captions: Lora 500, sentence case, 12px — no uppercase, no tracking
- Never bold (600+) in body text — use italic for emphasis, not weight
- Line-height: 1.75 body (generous — this is reading-first), 1.2 headings
- Max line-length: 65ch — never wider, reading comfort is sacred
- Letter-spacing: -0.01em at 24px+ display, 0 on body — no artificial tracking

---

## Palette

Two colours. That's all.

```css
--ds-bg:           #FAF8F4;    /* aged paper — warm, slightly yellow */
--ds-surface:      #FFFFFF;    /* clean white for cards — contrast with bg */
--ds-border:       #D4C9B0;    /* warm tan — like aged book pages */
--ds-border-strong:#B8A898;    /* for horizontal rules, separators */
--ds-text:         #2C2416;    /* deep warm brown — not black, not gray */
--ds-text-muted:   #8C7B5E;    /* secondary text, captions, metadata */
--ds-text-light:   #B8A898;    /* footnotes, dates, very secondary */
--ds-accent:       #8B1A1A;    /* deep crimson — Criterion red */
--ds-accent-hover: #701515;
--ds-accent-light: rgba(139, 26, 26, 0.08);
--ds-error:        #8B1A1A;    /* same as accent — errors are just red */
--ds-success:      #2A5438;    /* deep forest green */
```

**Rules:**
- Exactly two colours: warm brown-black text and deep crimson accent
- No blue, no purple, no orange — the palette is as restrained as the typography
- Accent used ONLY for: links, active states, and the single primary CTA
- All other interactive states use opacity changes on the text colour

---

## Shape & spacing

```css
--ds-radius:    2px;     /* barely there — books don't have rounded corners */
--ds-radius-lg: 4px;
```

**Reading-first spacing:**
- Body text line-height: 1.75 — non-negotiable
- Paragraph spacing: 1.25em (margin-bottom on p) — let ideas breathe
- Card padding: 28px — generous
- Section gaps: 48–64px — content breathes like chapters
- Max content width: 65ch or 720px — never wider

**Horizontal rules (used as section separators):**
```css
hr {
  border: none;
  border-top: 1px solid var(--ds-border);
  margin: 48px 0;
}

/* Ornamental break — for chapter-like divisions */
.ornament::before {
  content: '* * *';
  display: block;
  text-align: center;
  color: var(--ds-text-muted);
  font-family: var(--ds-font-body);
  font-style: italic;
  margin: 48px 0;
}
```

---

## Motion

```css
--ds-duration: 200ms;
--ds-easing:   ease-out;
```

**Rules:**
- Fade only — no transforms, no scale, no slide
- Page entry: single fade-in for the whole content area, no stagger
- Hover: colour change on links and buttons — nothing else moves
- No animated backgrounds, no gradient shifts, no loading spinners
  (use a simple "Loading…" text in italic instead)
- Cursor: default pointer everywhere — this aesthetic avoids the hand cursor on links
  (use text-decoration underline for links instead)

```css
@keyframes ds-fade {
  from { opacity: 0; }
  to   { opacity: 1; }
}
```

---

## Component specs

### Button

```tsx
// Primary — restrained, crimson, no theatrics
<button className="px-5 py-2 bg-[var(--ds-accent)] text-white
                   font-[family-name:var(--ds-font-body)] text-sm font-medium italic
                   rounded-[var(--ds-radius)]
                   hover:bg-[var(--ds-accent-hover)]
                   transition-colors duration-[200ms]
                   disabled:opacity-50">
  Continue
</button>

// Ghost — just text with underline (inline link style)
<button className="text-[var(--ds-accent)] font-[family-name:var(--ds-font-body)]
                   text-sm italic underline underline-offset-2
                   hover:text-[var(--ds-accent-hover)]
                   transition-colors duration-[200ms]
                   bg-transparent border-none cursor-pointer">
  See more →
</button>
```

### Input

```tsx
<input className="w-full px-4 py-2.5 bg-[var(--ds-surface)] border border-[var(--ds-border)]
                  font-[family-name:var(--ds-font-body)] text-sm italic text-[var(--ds-text)]
                  placeholder:text-[var(--ds-text-light)] placeholder:not-italic
                  rounded-[var(--ds-radius)]
                  focus:outline-none focus:border-[var(--ds-accent)]
                  transition-colors duration-[200ms]" />
```

The italic input text is a deliberate touch — it signals "your words, not the system's."

### Card

```tsx
<div className="bg-[var(--ds-surface)] border border-[var(--ds-border)]
                rounded-[var(--ds-radius-lg)] p-7">
  {/* No shadow — border is the boundary. White surface on cream bg is enough. */}
</div>
```

### Chat message (agent)

```tsx
<div className="max-w-[65ch] mb-6">
  <p className="text-xs font-medium text-[var(--ds-text-muted)]
                font-[family-name:var(--ds-font-body)] mb-2">
    Agent
  </p>
  <p className="text-[15px] leading-[1.75] text-[var(--ds-text)]
                font-[family-name:var(--ds-font-body)]">
    {content}
  </p>
</div>
```

---

## What to avoid

- No sans-serif fonts anywhere in the UI — this system is committed to the serif
- No high-saturation colours — the crimson accent should never be bright/neon
- No shadows — trust the border and background contrast
- No bold weight on body text — use italic for emphasis
- No animations beyond fades — nothing should move
- No uppercase labels — sentence case is more literary
- No wide content areas — 65ch max-width is not a guideline, it's a reading requirement
- No emoji anywhere in the UI — they shatter the aesthetic instantly
- No rounded corners beyond 4px — precision and restraint
