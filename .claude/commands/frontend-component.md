# /frontend-component — Generate a React component with tests

Create a React component named **$ARGUMENTS**.

## Check the component library first

Before scaffolding anything, check `src/components/ui/` (see `frontend/CLAUDE.md → Component
Library`): Button, Input, Textarea, Label, Badge, Avatar, Spinner, Separator, Skeleton, Card,
Checkbox, RadioGroup, Switch, Select, Dialog, Popover, Tooltip, DropdownMenu, Alert, Toast,
Accordion, Tabs, Progress. If $ARGUMENTS matches or is a thin variant of one of these, use or
extend the existing component — do not scaffold a duplicate. Only continue below if the library
genuinely has nothing that fits.

## Where to put it

- **Shared, reusable UI primitive** (generic, not tied to one feature/page) → `src/components/ui/$ARGUMENTS/$ARGUMENTS.tsx`
  — follow the same `--ds-*`-token, forwardRef, a11y-tested pattern as the rest of the library.
- **Shared but feature-specific component** (used or likely to be used in 2+ pages, but not a
  generic primitive) → `src/components/$ARGUMENTS/$ARGUMENTS.tsx`
- **Page-scoped component** (belongs to one page) → `src/pages/<Page>/components/$ARGUMENTS/$ARGUMENTS.tsx`

If the name implies ownership (e.g., "ChatMessage" → Chat page, "AuthForm" → Login/Register),
use the page-scoped path. If genuinely generic and not already in the library (e.g., "EmptyState",
"PageHeader"), use `src/components/ui/`.

## Files to generate

1. `<dir>/$ARGUMENTS/$ARGUMENTS.tsx` — the component
2. `<dir>/$ARGUMENTS/$ARGUMENTS.test.tsx` — unit + a11y tests
3. `<dir>/$ARGUMENTS/index.ts` — named re-export

## Component requirements

- Named export (not default) for shared components; default export is okay for page components
- `React.forwardRef` with the correct element type
- Accept `className?: string` and spread `...props` onto the root element
- Define a `<ComponentName>Props` interface above the component
- Use `cn()` from `src/lib/utils` for className merging

```tsx
// Template
import React from "react"
import { cn } from "../../lib/utils"

export interface $ARGUMENTSProps extends React.HTMLAttributes<HTMLDivElement> {
  // Add component-specific props here
}

export const $ARGUMENTS = React.forwardRef<HTMLDivElement, $ARGUMENTSProps>(
  ({ className, ...props }, ref) => {
    return (
      <div ref={ref} className={cn("", className)} {...props} />
    )
  }
)
$ARGUMENTS.displayName = "$ARGUMENTS"
```

Adjust the root element type to match what the component actually renders
(e.g., `HTMLButtonElement` / `<button>` for interactive elements).

## Test requirements

The a11y test uses `jest-axe`. If not installed:
```bash
npm install --save-dev jest-axe @types/jest-axe
```

- One a11y test using `jest-axe`
- One ref-forwarding test confirming the ref is attached
- Tests for each significant variant or interactive state
- Test behavior and output — not class names or implementation details
- Wrap in `<QueryClientProvider>` if the component uses TanStack Query hooks

```tsx
// Test template
import { render, screen } from "@testing-library/react"
import { axe, toHaveNoViolations } from "jest-axe"
import { expect } from "vitest"
import { $ARGUMENTS } from "./$ARGUMENTS"

expect.extend(toHaveNoViolations)

describe("$ARGUMENTS", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(<$ARGUMENTS />)
    expect(await axe(container)).toHaveNoViolations()
  })

  it("forwards ref to the root element", () => {
    const ref = React.createRef<HTMLDivElement>()
    render(<$ARGUMENTS ref={ref} />)
    expect(ref.current).toBeInstanceOf(HTMLDivElement)
  })
})
```

## Read first

Before generating, read `frontend/CLAUDE.md` to match the project's conventions
for imports, styling, and testing setup.
