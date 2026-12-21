# Design System: Playful — "Joyful & Vibrant"

> Load alongside `_base.md`.
> Aesthetic direction: High-saturation, illustrated, bouncy. Duolingo, Figma, Mailchimp,
> Toss, Cal.com. The interface celebrates the user.
> It has a sense of humour and isn't afraid to show it.

---

## Aesthetic intent

For agents aimed at non-technical end users, learning tools, onboarding flows,
habit builders, or any context where the goal is to make the interaction feel
rewarding and fun. It earns engagement through warmth and delight, not utility alone.
The user shouldn't feel like they're using software — they should feel like
they're doing something they actually want to do.

The one thing users remember: "It made me smile. Which is weird for an app."

---

## Typography

```css
--ds-font-display: 'Fredoka', sans-serif;   /* Google Fonts — rounded, friendly, warm */
--ds-font-body:    'Nunito', sans-serif;    /* Google Fonts — round letterforms, very readable */
```

```html
<!-- Add to index.html <head> -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Fredoka:wght@500;600;700&family=Nunito:wght@400;500;600;700&display=swap" rel="stylesheet">
```

**Rules:**
- Display / headings: Fredoka 600–700 — the rounded letterforms are the aesthetic
- Body: Nunito 400–500 — similarly rounded, very legible, friendly
- Never all-caps — it kills the warmth
- Letter-spacing: 0 everywhere — no condensing or tracking
- Line-height: 1.7 — generous, comfortable, unhurried
- Large accent text (hero, metric highlights): Fredoka 700 at 32px+

---

## Palette

Three colours work together. Pick the right variant based on the agent's domain:

### Variant A — Coral & Teal (general purpose, energetic)
```css
--ds-bg:        #FFFBF0;    /* warm cream */
--ds-surface:   #FFFFFF;
--ds-border:    #FFE0B2;    /* warm peach */
--ds-text:      #2D2D2D;
--ds-text-muted:#9E9E9E;
--ds-accent:    #FF6B6B;    /* coral red */
--ds-accent-hover: #E85555;
--ds-accent-light: #FFE8E8;
--ds-secondary: #4ECDC4;    /* teal */
--ds-tertiary:  #FFE66D;    /* golden yellow */
```

### Variant B — Purple & Green (learning, growth)
```css
--ds-bg:        #F8F4FF;
--ds-surface:   #FFFFFF;
--ds-border:    #E4D8FF;
--ds-text:      #1A0A2E;
--ds-text-muted:#8B7DAA;
--ds-accent:    #7C3AED;    /* vivid purple — Duolingo energy */
--ds-accent-hover: #6D28D9;
--ds-accent-light: #EDE9FE;
--ds-secondary: #10B981;    /* green for correct/success */
--ds-tertiary:  #F59E0B;    /* amber for streaks/progress */
```

**Use Variant A as default. Variant B for learning/habit agents.**

**Rules:**
- Always have three active colours: accent, secondary, tertiary — use all three
- Backgrounds are always light/warm — no dark mode in the playful system
- Accent for CTAs; secondary for success/completion; tertiary for badges and streaks
- Text is dark charcoal — never black, never cold gray

---

## Shape & spacing

```css
--ds-radius:    20px;       /* very rounded — the rounded corners ARE the design */
--ds-radius-lg: 28px;
--ds-radius-xl: 36px;
--ds-radius-pill: 9999px;  /* used everywhere — buttons, tags, avatars */
```

**Spacing:** Generous. Padding 20–28px on cards. Large tap targets (min 44px height on interactive).
The UI should feel spacious and relaxed even when there's content.

**Shadow:** Coloured shadows — not gray:
```css
--ds-shadow-sm: 0 2px 8px rgba(255, 107, 107, 0.15);
--ds-shadow:    0 6px 20px rgba(255, 107, 107, 0.20);
--ds-shadow-offset: 4px 4px 0 rgba(255, 107, 107, 0.25);  /* playful offset */
```

---

## Motion

```css
--ds-duration: 250ms;
--ds-easing:   cubic-bezier(0.34, 1.56, 0.64, 1);   /* spring — the signature bounce */
```

**Rules:**
- Buttons scale on hover (1.04) and press (0.94) — they feel physical
- Correct answer / success: scale(1.0) → scale(1.15) → scale(1.0) "pop" animation
- Page entry: elements bounce in with stagger (80ms delay per element)
- Completion: confetti, checkmark spin, or star burst (use sparingly — for real milestones)
- Error: horizontal shake (wiggle), NOT a red flash — friendly correction, not alarm

```css
@keyframes ds-bounce-in {
  0%   { opacity: 0; transform: scale(0.6); }
  70%  { transform: scale(1.08); }
  100% { opacity: 1; transform: scale(1); }
}

@keyframes ds-wiggle {
  0%, 100% { transform: translateX(0); }
  20%       { transform: translateX(-6px); }
  40%       { transform: translateX(6px); }
  60%       { transform: translateX(-4px); }
  80%       { transform: translateX(4px); }
}

@keyframes ds-pop {
  0%   { transform: scale(1); }
  50%  { transform: scale(1.15); }
  100% { transform: scale(1); }
}
```

---

## Component specs

### Button

```tsx
// Primary — pill shape, coloured shadow, bouncy
<button className="px-6 py-3 bg-[var(--ds-accent)] text-white
                   text-sm font-bold font-[family-name:var(--ds-font-body)]
                   rounded-[var(--ds-radius-pill)]
                   shadow-[0_4px_0_var(--ds-accent-hover)]
                   hover:shadow-[0_6px_0_var(--ds-accent-hover)] hover:-translate-y-0.5
                   active:shadow-none active:translate-y-1
                   transition-all duration-[250ms] ease-[cubic-bezier(0.34,1.56,0.64,1)]
                   disabled:opacity-50">
  Let's go! 🎉
</button>
```

The "bottom shadow" (not box-shadow blur, but solid offset) is the signature playful button treatment.

### Input

```tsx
<input className="w-full px-5 py-3 bg-white border-2 border-[var(--ds-border)]
                  text-sm font-[family-name:var(--ds-font-body)] text-[var(--ds-text)]
                  placeholder:text-[var(--ds-text-muted)]
                  rounded-[var(--ds-radius)]
                  focus:outline-none focus:border-[var(--ds-accent)]
                  focus:shadow-[0_0_0_4px_var(--ds-accent-light)]
                  transition-all duration-[250ms]" />
```

### Card

```tsx
<div className="bg-[var(--ds-surface)] border-2 border-[var(--ds-border)]
                rounded-[var(--ds-radius-lg)] p-6
                shadow-[var(--ds-shadow)]
                hover:-translate-y-1 hover:shadow-[var(--ds-shadow-offset)]
                transition-all duration-[250ms] ease-[cubic-bezier(0.34,1.56,0.64,1)]">
  {content}
</div>
```

### Chat message (agent)

```tsx
<div className="flex gap-3 max-w-[70ch]">
  <div className="w-9 h-9 rounded-[var(--ds-radius-pill)]
                  bg-[var(--ds-accent)] flex-shrink-0
                  flex items-center justify-center text-lg">
    🤖
  </div>
  <div className="bg-white border-2 border-[var(--ds-border)]
                  rounded-[var(--ds-radius-lg)] rounded-tl-[4px]
                  px-4 py-3 shadow-[var(--ds-shadow-sm)]">
    <p className="text-sm leading-[1.7] font-[family-name:var(--ds-font-body)]
                  text-[var(--ds-text)]">{content}</p>
  </div>
</div>
```

---

## What to avoid

- No muted, desaturated colours — everything should feel alive
- No sharp corners (0–4px radius) — rounded corners ARE the personality
- No monospace fonts in the UI — they signal technical precision, not play
- No subtle animations — if you're going to animate, commit to it (the bounce IS the point)
- No dark backgrounds — the playful system lives in the light
- No uppercase labels — sentence case or title case only
- No heavy drop shadows (hard gray) — use the coloured offset shadow or soft colour-tinted blur
