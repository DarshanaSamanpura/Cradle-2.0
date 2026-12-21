import type { ReactElement } from "react";
import { Link } from "react-router-dom";
import { cn } from "../lib/utils";

const HIDDEN = "(not visible to you)";

/**
 * A case reference, `<resource>:<id>`, as a link to its case view — except a
 * record the viewer cannot read, which the server sends as
 * `<resource>:(not visible to you)`: that is shown as it comes, muted, and is
 * never a link. Rule F11 in docs/guides/FRONTEND-CONFORMANCE.md — a screen
 * never hides such a step or guesses at what it was.
 */
export function CaseRef({ caseRef, to = defaultCasePath, linked = true, className }: CaseRefProps): ReactElement {
  const chip = "inline-flex items-center rounded border px-1.5 font-mono text-xs";
  if (caseRef.endsWith(HIDDEN)) {
    return (
      <span className={cn(chip, "border-dashed text-[var(--ds-text-muted)]", className)}
        title="A record you cannot read">
        {caseRef}
      </span>
    );
  }
  if (!linked) return <span className={cn(chip, className)}>{caseRef}</span>;
  return <Link to={to(caseRef)} className={cn(chip, "hover:text-[var(--ds-accent)]", className)}>{caseRef}</Link>;
}

function defaultCasePath(caseRef: string): string {
  return `/process/cases/${encodeURIComponent(caseRef)}`;
}

interface CaseRefProps {
  caseRef: string;
  /** Where a visible case links to; defaults to `/process/cases/<ref>`. */
  to?: (caseRef: string) => string;
  /**
   * False shows the reference without a link — pass
   * `useCan("org_process:read_case")`, so someone who cannot open cases (an
   * inbox user, say) is not sent to a page that redirects them.
   */
  linked?: boolean;
  className?: string;
}
