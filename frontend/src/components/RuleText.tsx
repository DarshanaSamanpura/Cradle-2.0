import type { ReactElement } from "react";
import { cn } from "../lib/utils";

/**
 * A limit on a delegation, or a subscription's filter, shown the way a person
 * approved it: the sentence first, the expression that runs only behind
 * "The rule that runs". Rule F10 in docs/guides/FRONTEND-CONFORMANCE.md — a
 * screen never shows an expression on its own.
 *
 * With no rule (`sentence` null) it shows `empty`, e.g. "No limit".
 */
export function RuleText({ sentence, expression, empty = "None", className }: RuleTextProps): ReactElement {
  if (!sentence) return <span className={cn("text-[var(--ds-text-muted)]", className)}>{empty}</span>;
  return (
    <span className={cn("inline-flex flex-col gap-1", className)}>
      <q className="font-medium">{sentence}</q>
      {expression && (
        <details className="text-xs text-[var(--ds-text-muted)]">
          <summary className="cursor-pointer">The rule that runs</summary>
          <code className="break-all">{expression}</code>
        </details>
      )}
    </span>
  );
}

interface RuleTextProps {
  /** The plain-language sentence a person approved — always present with a rule. */
  sentence: string | null;
  /** The expression the server evaluates (`condition` or `filter`). */
  expression: string | null;
  /** What to show when there is no rule. */
  empty?: string;
  className?: string;
}
