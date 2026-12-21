---
name: frontend-design
description: Create distinctive, production-grade frontend interfaces with high design quality. Use this skill when the user asks to build web components, pages, or applications. Generates creative, polished code that avoids generic AI aesthetics.
---

This skill guides creation of distinctive, production-grade frontend interfaces that avoid generic "AI slop" aesthetics. Implement real working code with exceptional attention to aesthetic details and creative choices.

The user provides frontend requirements: a component, page, application, or interface to build. They may include context about the purpose, audience, or technical constraints.

## Design Thinking

Before coding, understand the context and commit to a BOLD aesthetic direction:

- **Purpose**: What problem does this interface solve? Who uses it?
- **Tone**: Pick an extreme: brutally minimal, maximalist chaos, retro-futuristic, organic/natural, luxury/refined, playful/toy-like, editorial/magazine, brutalist/raw, art deco/geometric, soft/pastel, industrial/utilitarian, etc. Use these for inspiration but design one that is true to the aesthetic direction.
- **Constraints**: Technical requirements (framework, performance, accessibility).
- **Differentiation**: What makes this UNFORGETTABLE? What's the one thing someone will remember?

**CRITICAL**: Choose a clear conceptual direction and execute it with precision. Bold maximalism and refined minimalism both work — the key is intentionality, not intensity.

Then implement working code (HTML/CSS/JS, React, Vue, etc.) that is:

- Production-grade and functional
- Visually striking and memorable
- Cohesive with a clear aesthetic point-of-view
- Meticulously refined in every detail

## Frontend Aesthetics Guidelines

Focus on:

- **Typography**: Choose fonts that are beautiful, unique, and interesting. Avoid generic fonts like Arial and Inter; opt instead for distinctive choices that elevate the frontend's aesthetics. Pair a distinctive display font with a refined body font.
- **Color & Theme**: Commit to a cohesive aesthetic. Use CSS variables for consistency. Dominant colors with sharp accents outperform timid, evenly-distributed palettes.
- **Motion**: Use animations for effects and micro-interactions. Prioritize CSS-only solutions for HTML. Use Motion library for React when available. Focus on high-impact moments: one well-orchestrated page load with staggered reveals (animation-delay) creates more delight than scattered micro-interactions. Use scroll-triggering and hover states that surprise.
- **Spatial Composition**: Unexpected layouts. Asymmetry. Overlap. Diagonal flow. Grid-breaking elements. Generous negative space OR controlled density.
- **Backgrounds & Visual Details**: Create atmosphere and depth rather than defaulting to solid colors. Add contextual effects and textures that match the overall aesthetic. Apply creative forms like gradient meshes, noise textures, geometric patterns, layered transparencies, dramatic shadows, decorative borders, and grain overlays.

NEVER use generic AI-generated aesthetics like overused font families (Inter, Roboto, Arial, system fonts, Space Grotesk), clichéd color schemes (particularly purple gradients on white backgrounds), predictable layouts and component patterns, and cookie-cutter design that lacks context-specific character.

Interpret creatively and make unexpected choices that feel genuinely designed for the context. No design should be the same. Vary between light and dark themes, different fonts, different aesthetics. NEVER converge on common choices across generations.

**IMPORTANT**: Match implementation complexity to the aesthetic vision. Maximalist designs need elaborate code with extensive animations and effects. Minimalist or refined designs need restraint, precision, and careful attention to spacing, typography, and subtle details. Elegance comes from executing the vision well.

## Cradle-Specific Notes

When building for a Hipo Agent frontend:

- **Check `frontend/src/components/ui/` before building anything new.** A shared, hand-rolled
  component library already exists — Button, Input, Textarea, Label, Badge, Avatar, Spinner,
  Separator, Skeleton, Card, Checkbox, RadioGroup, Switch, Select, Dialog, Popover, Tooltip,
  DropdownMenu, Alert, Toast, Accordion, Tabs, Progress (see `frontend/CLAUDE.md → Component
  Library`). Compose the feature or page from these first. Only hand-build a new primitive when
  the library genuinely has nothing that fits — and if you do, put it through the same
  `--ds-*`-token, forwardRef, a11y-tested pattern the rest of the library uses, not a one-off.
- The stack is **React 19 + TypeScript + Tailwind CSS 3.4**. Generate code for this stack.
- Use CSS custom properties (`--var`) for design tokens so they can be overridden per agent.
  The library's primitives already read `--ds-*` tokens — a new preset restyles them
  automatically without touching component code.
- The existing Tailwind config has a `cradle` palette (purple/ink). You may extend it but do not remove it — it's used by the auth and layout scaffolding.
- Chat components must preserve the **AG-UI chat transport** in `frontend/src/lib/agui.ts` and `lib/chat.ts`. Never rewrite the connection logic, only the visual layer.
- All new components ship with a colocated Vitest test (`<Name>/<Name>.test.tsx`, per
  `.claude/commands/frontend-component.md`). Coverage must stay at or above 70%.
- Check `docs/prompts/design-systems/` for any loaded design system preset — if one is active, its tokens and aesthetic direction take precedence over your default choices.
