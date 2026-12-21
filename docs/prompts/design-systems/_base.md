# Cradle Frontend — Base Context

> This file is always loaded alongside a design system preset.
> It sets the technical ground rules so the preset can focus purely on aesthetics.

---

## Stack

- **Framework**: React 19 + TypeScript (strict mode)
- **Styling**: Tailwind CSS 3.4 — utility-first, plus the shared hand-rolled component
  library in `frontend/src/components/ui/` (no external component library runtime dependency)
- **Build**: Vite 6
- **State**: Zustand 5 (auth only); React Query 5 (server state); local `useState` for everything else
- **Routing**: React Router DOM 7
- **Testing**: Vitest + React Testing Library; 70% coverage threshold on all new code

---

## Existing design tokens (do not remove)

The following tokens exist in `tailwind.config.js` and are used by auth/layout scaffolding. Extend them; never remove them:

```js
colors: {
  cradle: {
    50:  '#f5f3ff',   // light purple bg
    500: '#7c5cff',   // primary purple
    700: '#5b3fd1',   // hover purple
  },
  ink: '#1a1a1a',     // near-black text
}
```

When a design system preset introduces a new primary palette, it adds to the Tailwind config via CSS custom properties — it does not overwrite the `cradle` namespace.

---

## Non-negotiable implementation rules

1. **CSS custom properties for tokens.** Every design system must declare its palette, radius, and typography as `--ds-*` CSS variables at `:root`. Tailwind classes reference them. This makes per-agent theming possible without a rebuild.

2. **Chat streaming is sacred.** The AG-UI chat client in `frontend/src/lib/agui.ts` and `lib/chat.ts` is never touched during design work. Style the chat surface; leave the connection logic alone.

3. **Every new component ships with a test.** Add to `frontend/tests/`. The test checks that the component renders without crashing and that key interactive states work (disabled, loading, error). Coverage stays ≥70%.

4. **Google Fonts via `<link>` in `index.html`.** Never bundle fonts as files. Add the `<link>` tag; reference the font-family in the CSS variable.

5. **Reuse the shared component library — don't rebuild primitives per preset.** `frontend/src/components/ui/` has 23 hand-rolled primitives (Button, Input, Dialog, Select, Toast, etc. — see `frontend/CLAUDE.md → Component Library`). They already read the `--ds-*` tokens below, so a new preset restyles them automatically just by resolving those variables — no component code changes per preset. Still **no Radix, shadcn, MUI, or Chakra as a runtime dependency**: the library itself is the hand-rolled, Tailwind-only "shadcn-style" implementation that satisfies this rule. Only write a bespoke one-off component when the shared library genuinely has nothing that fits. (The "Component specs" subsections in the individual preset files below predate this library and are now superseded reference material, not something to regenerate — they haven't been rewritten yet.)

6. **Accessibility baseline.** All interactive elements have `aria-label` or visible label text. Focus states are always visible (never `outline: none` without a replacement). Colour contrast ≥ 4.5:1 for body text.

---

## CSS variable convention

```css
:root {
  /* typography */
  --ds-font-display: 'YourDisplayFont', serif;
  --ds-font-body:    'YourBodyFont', sans-serif;

  /* palette */
  --ds-bg:           #ffffff;
  --ds-surface:      #f9f9f9;
  --ds-border:       #e5e5e5;
  --ds-text:         #111111;
  --ds-text-muted:   #666666;
  --ds-accent:       #your-accent;
  --ds-accent-hover: #your-accent-dark;
  --ds-error:        #your-error;
  --ds-fill:         color-mix(in srgb, var(--ds-accent) 12%, var(--ds-surface));
                                   /* a field the assistant filled; light, never a warning */

  /* text drawn on top of --ds-accent / --ds-error (buttons, badges).
     Defaults to white — only override when the accent/error colour is
     light or bright enough that white text fails contrast (e.g. a lime
     or yellow accent needs a dark foreground instead). See bold.md and
     neon-brutalist.md for worked examples of the override. */
  --ds-accent-fg:    #ffffff;
  --ds-error-fg:     #ffffff;

  /* shape */
  --ds-radius:       4px;          /* base border-radius */
  --ds-radius-lg:    8px;

  /* motion */
  --ds-duration:     200ms;
  --ds-easing:       ease-out;
}
```

The preset file resolves every variable. Claude does not invent values; it uses what the preset specifies.
