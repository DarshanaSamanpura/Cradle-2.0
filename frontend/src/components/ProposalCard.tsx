import type { ReactElement, ReactNode } from "react";
import { RuleText } from "./RuleText";
import { MEMORY_PARTS } from "../lib/memory";
import { cn } from "../lib/utils";
import type { SetupProposal } from "../types/org";

/**
 * One setup proposal in plain words, for the card a person confirms before
 * anything is applied (rule 7 in docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md).
 * Screens render proposals with this rather than switching on their kinds
 * themselves (rule F9); limits and filters come out through `RuleText` (F10).
 *
 * `capabilityWords` turns a key into the project's own words ("email
 * suppliers" for `supplier_message:send`); `eventWords` is the seat page's
 * `event_descriptions`. Without them the keys are shown as they are.
 */
export function ProposalCard({ proposal, capabilityWords = (k) => k, eventWords = {}, className }: ProposalCardProps): ReactElement {
  return (
    <div className={cn("flex flex-col gap-1 text-sm", className)}>
      {lines(proposal, capabilityWords, (k) => eventWords[k] ?? k)}
    </div>
  );
}

function lines(p: SetupProposal, cap: (key: string) => string, event: (key: string) => string): ReactNode {
  const list = (keys: string[]): string => keys.map(cap).join(", ");
  switch (p.kind) {
    case "delegate":
      return <p>May now: {list(p.capabilities)}</p>;
    case "revoke":
      return <p>May no longer: {list(p.capabilities)}</p>;
    case "limit":
      return p.condition === null
        ? <p>No limit on {cap(p.capability)}: within it, it acts alone</p>
        : <><p>Limit on {cap(p.capability)}:</p><RuleText sentence={p.description} expression={p.condition} /></>;
    case "ask_first":
      return <p>{p.ask ? `Asks you before each: ${cap(p.capability)}` : `Goes ahead without asking, within its limit: ${cap(p.capability)}`}</p>;
    case "subscribe":
      return (
        <>
          <p>Starts work on its own: {event(p.event_key)}</p>
          {p.filter && <RuleText sentence={p.filter_description} expression={p.filter} />}
          {p.pile && <p className="text-[var(--ds-text-muted)]">Checks for missed work in {p.pile}{p.stuck_after_hours ? `, and tells you after ${p.stuck_after_hours} h` : ""}</p>}
        </>
      );
    case "unsubscribe":
      return <p>No longer starts on its own: {event(p.event_key)}</p>;
    case "budget":
      return p.cap === null
        ? <p>No {p.period}ly budget for {p.metric}</p>
        : <p>Budget: {p.cap.toLocaleString()} {p.metric} a {p.period}; warns you at {Math.round(p.warn_at * 100)}%, stops and asks at 100%</p>;
    case "deadline":
      return <p>Questions nobody answers go up after {p.hours} hours</p>;
    case "describe":
      return (
        <>
          <p>Its job, from now on:</p>
          <p className="whitespace-pre-wrap text-[var(--ds-text-muted)]">{p.description}</p>
        </>
      );
    case "memory":
      return (
        <>
          <p>What it keeps in memory, from now on:</p>
          {MEMORY_PARTS.map(({ key, heading }) => (
            <div key={key}>
              <p className="font-medium">{heading}</p>
              <p className="whitespace-pre-wrap text-[var(--ds-text-muted)]">{p[key] || "Nothing agreed for this part."}</p>
            </div>
          ))}
          {p.missing.length > 0 && (
            <p className="text-[var(--ds-text-muted)]">
              It would also link to {p.missing.join(", ")}, which this system does not offer yet — ask your developer.
            </p>
          )}
        </>
      );
  }
}

interface ProposalCardProps {
  proposal: SetupProposal;
  capabilityWords?: (capability: string) => string;
  eventWords?: Record<string, string>;
  className?: string;
}
