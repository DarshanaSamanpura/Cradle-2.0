import type { ReactElement } from "react";
import { cn } from "../lib/utils";

/**
 * Marks an agent wherever one appears — the chart, the process map, an inbox
 * item's "from", a conversation — distinct from people's initials (checklist
 * C9 in docs/guides/FRONTEND-CONFORMANCE.md). Takes its colour from the text.
 * Decorative next to a name; give it a `label` when it stands alone.
 */
export function AgentIcon({ label, className }: AgentIconProps): ReactElement {
  return (
    <svg viewBox="0 0 24 24" className={cn("inline-block h-4 w-4 shrink-0", className)}
      role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}
      focusable="false">
      <circle cx="12" cy="2.6" r="1.4" fill="currentColor" />
      <path d="M12 4v2.2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      <rect x="4.5" y="6.2" width="15" height="12.6" rx="3.4" fill="none" stroke="currentColor" strokeWidth="1.8" />
      <circle cx="9.3" cy="11.6" r="1.6" fill="currentColor" />
      <circle cx="14.7" cy="11.6" r="1.6" fill="currentColor" />
      <path d="M9.6 15.4h4.8M2.4 10.5v3.6M21.6 10.5v3.6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

interface AgentIconProps {
  /** Accessible name when the icon stands alone, e.g. "agent". */
  label?: string;
  className?: string;
}
