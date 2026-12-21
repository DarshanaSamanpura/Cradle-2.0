# Design System: Custom — Conversational Interview Guide

> **This file is for Claude Code, not the developer.**
> The developer never reads this. They just talk to you in the chat.
> Your job is to work through the questions below conversationally —
> one at a time, in any order that feels natural — resolve every token,
> write the result into `AGENT.md §8 → Frontend design`, and save a
> new preset file so future sessions don't re-derive it.

---

## When to use this

Use this guide (instead of loading one of the 9 built-in presets) when:

- The developer explicitly says "custom", "my own brand", or "something different"
- None of the nine presets clearly fits after the visual interview
- The developer names a reference (a website, app, or brand) that doesn't match a preset
- The developer describes colour, font, or feel constraints that would require overriding
  more than 2 things in a preset (at that point, start from scratch)
- The developer says they have an **existing** design system, brand kit, CSS file,
  Figma export, or SKILL.md from somewhere else → use the BYO section below instead
  of the Q1–Q5 interview

---

## When the developer brings an existing design system

This path is for developers who already have design assets: a company brand guide,
a paid design kit (taste-skill, Tailwind UI, Shadcn theme, etc.), a self-designed CSS
file, or a SKILL.md from another source. **Don't run the Q1–Q5 interview on these
developers — they've already made the decisions. Your job is extraction, not invention.**

### Five input types — how to handle each

**Type 1 — External SKILL.md** (e.g. from taste-skill or another Claude Code skill)

Ask the developer to drop the file at `.claude/skills/<name>/SKILL.md`. Claude Code
auto-loads all skill files in that directory, so it will run alongside the built-in
`frontend-design` SKILL.md. Then:
- Read the external SKILL.md and extract the key `--ds-*`-compatible tokens from it
  (colours, fonts, radius, motion).
- Map them to the `--ds-*` namespace.
- Save the result as the agent's preset file (see "After extraction" below).
- If the external SKILL.md conflicts with a rule in `_base.md` (e.g., it forces
  `Inter` as the display font), the external SKILL.md wins for this agent — note
  the deviation in the aesthetic rationale section.

**Type 2 — Paid design system or token file** (e.g. Tailwind UI theme, Figma token JSON)

Ask the developer to paste the relevant CSS variables block or a JSON snippet.
Minimum viable input: primary colour, background colour, and font names. Then:
- Map the provided values to `--ds-*` names.
- Derive any missing tokens (accent-hover from accent, surface from bg, etc.)
  using the same derivation rules as the Q3 Colour section in the interview.
- If a font is listed that isn't on Google Fonts, check if it's a system font or
  an @font-face font the developer already loads. Note this in the preset file.

**Type 3 — URL** (developer points to a website or app)

Fetch the URL. Extract from the computed styles or visible design:
- Background and surface colours (usually in the body or main container)
- Primary text colour
- Accent/brand colour (usually links, buttons, or highlighted UI)
- Font families (from computed font-family or `<link>` tags)
- Approximate border radius (inspect buttons/cards)
- Approximate motion feel (present / absent / bouncy / snap)

Map to `--ds-*` tokens and derive missing values. Note the source URL in the
aesthetic rationale: "Derived from [URL] — [one sentence describing what was kept
and what was adjusted]."

If the URL is unreachable, ask the developer for a screenshot or a list of their
brand colours and fonts instead.

**Type 4 — Own CSS** (developer pastes a `:root { }` block or a CSS file)

Read it directly. Map any variable names to `--ds-*` equivalents. If the developer
uses a different variable naming convention (e.g., `--color-primary`, `--font-sans`),
preserve a comment mapping:
```css
/* mapped from --color-primary */
--ds-accent: #3B82F6;
```
Derive missing tokens. Keep any extras the developer defined — add them to the
preset file as non-`--ds-*` variables the agent-specific code can use.

**Type 5 — Partial spec** (minimum viable: one colour + two adjectives)

If the developer gives you very little — a hex code, a brand name, two words —
treat this as a hybrid: use the BYO colour as the `--ds-accent` anchor, then run
a shortened Q1+Q2 vibe check to resolve the remaining tokens. The difference from
the full custom interview is that the accent is locked in, not derived from the vibe.

---

### After extraction — same two mandatory writes as the custom path

Once you've extracted the `--ds-*` tokens from whatever the developer provided:

**Write 1:** Save to `docs/prompts/design-systems/<agent-name>.md` using the same
structure as any of the 9 built-in presets. Add a header note:

```
> Source: <BYO — external SKILL.md | paid kit | URL | own CSS | partial spec>
> Original: <file path, URL, or "pasted by developer">
```

This makes the extracted system a first-class preset: versioned in git,
loadable by name in future sessions, and editable without going back to the
original source.

**Write 2:** Update `AGENT.md §8 → Frontend design`:

```
- Design approach: bring-your-own
- Design preset: bring-your-own → <agent-name>
- Primary colour override: <the BYO accent hex>
- Animation preference: <extracted or inferred>
- Custom overrides: <any deviations from the source, or "none">
- Energy level: <inferred from source>
- Prompt file: docs/prompts/design-systems/<agent-name>.md
```

---

### What counts as minimum viable input

You can always resolve a complete `--ds-*` token set from:
- **Just a primary colour** — derive everything else from it (bg = near-white or near-black
  depending on the accent's saturation, text from bg contrast, surface midpoint).
- **Just two adjectives** — infer a colour family and typography weight from them,
  same as Q1 in the interview.
- **A colour + two adjectives** — this is comfortable. Proceed without asking further.

If you have less than a primary colour AND no adjectives AND no URL AND no CSS, ask
one question: "What's the one colour that represents this brand?" That's enough.

---

---

## The interview — one question at a time

Work through these naturally. Don't fire them as a list. Wait for the answer.
Let each answer shape the next question. You don't need all five —
vibe + colour + one concrete detail is usually enough.

### Q1 — Vibe (always start here)

> "Describe how this agent should feel in 2–3 words or adjectives.
> Or name a brand, website, or app that has the right energy — even if it's
> a completely different industry."

**Interpreting the answer:**
- Abstract adjectives ("calm", "sharp", "premium") → you resolve them to design language
- Concrete references ("like Notion but darker", "Stripe vibes") → look up the reference mentally, extract its key design choices (colour posture, typography weight, density, motion)
- Both are fine — the reference is just a faster path to the same place

**What you're listening for:** the emotional register (formal/informal, slow/fast, light/dense)
and any strong aesthetic opinion (hates rounded things, loves monospace, wants dark mode).

---

### Q2 — Energy level (often answerable from Q1)

If vibe already tells you this, skip the question and note the level internally.
Ask only if you're genuinely unsure:

> "Is this a tool for focused, heads-down work — or something more
> conversational and easygoing? Or somewhere in between?"

**Scale:**
- 1–2 → calm, spacious, reading-heavy, slow motion or none
- 3   → professional, balanced, neutral density
- 4–5 → fast, dense, punchy, animation that snaps

---

### Q3 — Colour

> "Do you have a specific brand colour, or shall I pick one that fits
> what you've described?"

**If they give a colour** (hex, name, or description like "deep navy"):
- Use it as the accent. Build the bg/surface/border/text palette around it.
- Derive `accent-hover` by darkening ~15%. Derive `accent-light` by lightening ~88%.

**If they say "you decide":**
- Pick an accent that fits the vibe. Don't default to purple or blue — be specific
  and opinionated. Justify it in the aesthetic rationale (1 sentence).

**Never use:** pure black (#000) or pure white (#fff) for backgrounds —
use near-black (#0A0A0A–#1A1A1A) and near-white (#F8F8F6–#FAFAFA).

---

### Q4 — Motion preference

Only ask if it wasn't clear from Q1/Q2:

> "How much animation — barely any, smooth and subtle, or
> energetic and expressive?"

**Map to:**
- None / barely any → `--ds-duration: 0ms` (or 80ms for state changes only)
- Subtle → `--ds-duration: 180–250ms`, ease-out, fade + slight translate only
- Energetic → `--ds-duration: 100–120ms`, spring easing, offset shadows, scale on press

---

### Q5 — One hard constraint (optional, ask only if you sense one)

> "Is there anything you definitely want or definitely don't want?
> For example — must be dark mode, no rounded corners, has to match
> our existing logo colour, never use serif fonts?"

**This surfaces the veto.** One constraint the developer has strong feelings about
that you'd otherwise get wrong. If nothing comes up naturally, skip this entirely.

---

## Resolution — what to do after the conversation

Once you have enough (vibe + colour is the minimum), resolve all tokens without
asking further questions. Make decisions. Don't hedge with "you could use either X or Y".

### Step 1 — Write the CSS variables

Resolve every variable in the `_base.md` convention. No placeholders.

```css
:root {
  /* typography */
  --ds-font-display: '<DisplayFont>', <category>;   /* from Google Fonts */
  --ds-font-body:    '<BodyFont>', <category>;       /* from Google Fonts */

  /* palette */
  --ds-bg:           #______;
  --ds-surface:      #______;
  --ds-border:       #______;
  --ds-text:         #______;
  --ds-text-muted:   #______;
  --ds-accent:       #______;
  --ds-accent-hover: #______;
  --ds-accent-light: #______;   /* tint for badges/highlights — omit if not needed */
  --ds-accent-fg:    #______;   /* text colour on accent bg */
  --ds-error:        #______;
  --ds-success:      #______;

  /* shape */
  --ds-radius:    ___px;
  --ds-radius-lg: ___px;
  --ds-radius-xl: ___px;

  /* motion */
  --ds-duration: ___ms;
  --ds-easing:   ___________;
}
```

**Typography rules (enforced):**
- NEVER: Inter, Roboto, Arial, Space Grotesk, system-ui as display font
- Low energy (1–2): serif display (Fraunces, Playfair Display, Instrument Serif)
- Mid energy (3): clean geometric sans (Syne, DM Sans, Outfit)
- High energy (4–5): condensed / mono / expressive (JetBrains Mono, Bebas Neue, Space Mono)

### Step 2 — Write the Google Fonts link

```html
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=<DisplayFont>&family=<BodyFont>&display=swap" rel="stylesheet">
```

### Step 3 — Write the aesthetic rationale

3 sentences. Explain the key decisions so a future session understands the intent:

```
## Aesthetic rationale
[Why this palette — what does it say about the agent's personality?]
[Why these fonts — what's the typographic tone they set?]
[Why this motion/radius — what interaction feeling does it create?]
```

### Step 4 — Note component decisions

Brief notes (1 line each) on:
- Buttons: fill style, border, shadow type, hover effect
- Inputs: border weight, focus treatment
- Cards: shadow vs border, hover lift or not
- Chat bubbles: avatar treatment, bubble shape, sender label style

---

## After resolution — two mandatory writes

### Write 1: Save the resolved system as a new preset file

Save to `docs/prompts/design-systems/<agent-name>.md` using the same structure
as any of the 9 built-in presets (`minimal.md`, `warm.md`, `bold.md`, etc.). This makes it a first-class preset:
reusable, tweakable, and loadable by name in future sessions.

The file name is the agent's name from `AGENT.md §1`, lowercased, hyphenated.
Example: if the agent is "Lex Assistant" → `docs/prompts/design-systems/lex-assistant.md`.

### Write 2: Update AGENT.md §8 → Frontend design

Fill every field. Set status to 🟢. The prompt file field should point to the
newly saved preset, not to `custom.md`:

```
- Design preset: custom → <agent-name>
- Primary colour override: <hex> (the accent you resolved)
- Animation preference: <none | subtle | full>
- Custom overrides: <what was requested, or "none">
- Energy level: <1–5>
- Prompt file: docs/prompts/design-systems/<agent-name>.md
```

---

## In future sessions — silent loading

Once `AGENT.md §8 → Frontend design` is 🟢 and has a prompt file path:

1. Read that path.
2. Load `_base.md` + that file silently at the start of any FE task.
3. **Do not ask the developer what design system to use.** It is already decided.
4. If the developer asks to change the design, propose an AGENT.md diff first
   (per the BRD workflow), get confirmation, then update the preset file and the code
   in the same commit.
