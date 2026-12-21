# Cradle Prompt Library

This directory holds structured prompt templates that translate developer intent into consistent, high-quality AI instructions. The library is designed to grow — design systems today, other functionalities tomorrow.

---

## How it works

```
Developer picks a preset (see docs/prompts/design-systems/preview.html)
  → Claude loads: _base.md + <preset>.md
  → Developer optionally types free-form overrides
  → Claude generates consistent, non-generic UI
```

The templates do the hard work of translating a visual direction (which non-designers can't articulate) into concrete design decisions (which Claude can execute precisely).

---

## Directory structure

```
docs/prompts/
├── README.md                       ← you are here
└── design-systems/
    ├── preview.html                ← open in browser to browse all presets visually
    ├── _base.md                    ← always loaded; stack context + shared rules
    ├── minimal.md                  ← preset: "Calm & Focused"
    ├── warm.md                     ← preset: "Warm & Friendly"
    ├── bold.md                     ← preset: "Bold · Terminal-Core"
    ├── data-dense.md               ← preset: "Data-Dense Pro · Numbers First"
    ├── glass.md                    ← preset: "Glass · Soft Futurism"
    ├── playful.md                  ← preset: "Playful · Joyful & Vibrant"
    ├── cinematic.md                ← preset: "Cinematic Dark · Premium & Dramatic"
    ├── neon-brutalist.md           ← preset: "Neon Brutalist · Raw & Unapologetic"
    ├── cult-indie.md               ← preset: "Cult / Indie · Literary & Considered"
    ├── luthen.md                   ← preset: "Professional Teal · Light Analytics"
    └── custom.md                   ← conversational interview guide for free-form designs
```

All 9 presets are visualised in `docs/prompts/design-systems/preview.html` — open it in a browser.

---

## How to use a preset in a session

Simply tell Claude which preset you want at the start of a design request:

> "Use the **minimal** design system. Build me a settings page with user profile fields."

> "Use the **data-dense** design system. Add a metrics dashboard with 4 KPI cards."

> "Use the **glass** design system, but swap the accent to forest green."

> "Use the **playful** design system. Build an onboarding flow with a progress bar."

> "Use the **cinematic** design system. Make the chat page feel premium."

For fully custom designs — describe in plain English, Claude runs the `custom.md` interview:

> "My agent is a legal assistant — professional, dark navy, serif typography, no animations."

Claude will load `_base.md` + the matching preset file and execute against it. You don't
need to paste the file content — just name it (or describe it). Claude Code reads this
library automatically from `docs/prompts/`.

---

## Preset quick-reference

| Preset | Aesthetic | Best for |
|--------|-----------|----------|
| `minimal` | Editorial minimalism | Research, knowledge, writing tools |
| `warm` | Humanist & friendly | Companions, wellness, coaching |
| `bold` | Terminal-core | Dev tools, CLI, technical utilities |
| `data-dense` | Data dashboard | Analytics, monitoring, metrics |
| `glass` | Soft futurism | Consumer AI, premium assistants |
| `playful` | Joyful & vibrant | Learning, habits, onboarding |
| `cinematic` | Film-grade premium | Creative platforms, high-end AI |
| `neon-brutalist` | Editorial brutalism | Media, editorial, brand-forward |
| `cult-indie` | Literary & considered | Academic, long-form, writing tools |
| `luthen-dataplay` | Professional teal / light analytics | B2B data, billing, usage dashboards |
| `custom` | Free-form | Brand-specific or unique directions |

---

## How to add a new preset

1. Copy the structure of any existing preset (e.g. `minimal.md`).
2. Fill every design token with concrete, resolved values — not "choose a nice font"
   but "use Fraunces for headings, DM Sans for body at 14px".
3. Add a visual card to `docs/prompts/design-systems/preview.html`.
4. Add a row to the quick-reference table above.

---

