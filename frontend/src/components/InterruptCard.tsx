import { type ReactElement, useState } from "react";
import { AgentIcon } from "./AgentIcon";
import { Button } from "./ui/Button";
import { Textarea } from "./ui/Textarea";
import { cn } from "../lib/utils";
import type { ApprovalMetadata, Interrupt, InterruptAnswer } from "../types/agui";

/**
 * What an agent is waiting on, answered in the chat (CRADLE-DECISIONS.md #113): an
 * approval — the exact call it proposes — or a question. It is the inbox item
 * itself: answering here decides it there, as the person, and "Later" leaves it in
 * the inbox. Past its deadline it has moved up the chart and is no longer theirs.
 * Correcting a proposal's arguments is done in the inbox, and so is deciding one too
 * large to show here: nobody approves what they cannot see.
 */
export function InterruptCard({ interrupt, answer, disabled = false, onAnswer, className }:
  InterruptCardProps): ReactElement {
  const expired = interrupt.expiresAt !== undefined && interrupt.expiresAt !== null
    && Date.parse(interrupt.expiresAt) < Date.now();
  const approval = interrupt.reason === "confirmation" ? approvalOf(interrupt.metadata) : null;
  return (
    <section aria-label="Waiting for you" className={cn(
      "rounded-[var(--ds-radius)] border border-[var(--ds-border)] p-3 text-sm", className)}>
      <p className="flex items-start gap-2 whitespace-pre-wrap">
        <AgentIcon />
        <span>{interrupt.message}</span>
      </p>
      {approval && <Proposal approval={approval} />}
      {answer !== null ? <p className="mt-2 text-[var(--ds-text-muted)]">{said(answer)}</p>
        : expired ? (
          <p className="mt-2 text-[var(--ds-text-muted)]">
            This has moved up the chart — it is no longer yours to decide.
          </p>
        ) : approval?.too_large ? (
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <span className="text-[var(--ds-text-muted)]">
              This proposal is too large to show here — decide it in your inbox.
            </span>
            <Button size="sm" variant="ghost" disabled={disabled} onClick={() => onAnswer("later")}>
              Later
            </Button>
          </div>
        ) : approval ? (
          <div className="mt-2 flex flex-wrap gap-2">
            <Button size="sm" disabled={disabled}
              onClick={() => onAnswer({ decision: "approve", version: approval.version })}>
              Approve
            </Button>
            <Button size="sm" variant="outline" disabled={disabled}
              onClick={() => onAnswer({ decision: "reject", version: approval.version })}>
              Reject
            </Button>
            <Button size="sm" variant="ghost" disabled={disabled} onClick={() => onAnswer("later")}>
              Later
            </Button>
          </div>
        ) : <Question disabled={disabled} onAnswer={onAnswer} />}
    </section>
  );
}

function Proposal({ approval }: { approval: ApprovalMetadata }): ReactElement {
  return (
    <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
      <dt className="text-[var(--ds-text-muted)]">Action</dt>
      <dd>{approval.capability}</dd>
      {Object.entries(approval.arguments ?? {}).map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-[var(--ds-text-muted)]">{name}</dt>
          <dd>{typeof value === "string" ? value : JSON.stringify(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Question({ disabled, onAnswer }: { disabled: boolean;
  onAnswer: (answer: InterruptAnswer) => void }): ReactElement {
  const [text, setText] = useState("");
  return (
    <form className="mt-2 flex flex-col gap-2" onSubmit={(e) => {
      e.preventDefault();
      if (text.trim()) onAnswer({ answer: text.trim() });
    }}>
      <Textarea aria-label="Your answer" rows={2} value={text}
        onChange={(e) => setText(e.target.value)} />
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={disabled || !text.trim()}>Answer</Button>
        <Button type="button" size="sm" variant="ghost" disabled={disabled}
          onClick={() => onAnswer("later")}>
          Later
        </Button>
      </div>
    </form>
  );
}

function said(answer: InterruptAnswer): string {
  if (answer === "later") return "Later — it waits in your inbox.";
  if ("answer" in answer) return `You answered: ${answer.answer}`;
  return answer.decision === "approve" ? "You approved it." : "You rejected it.";
}

function approvalOf(metadata: unknown): ApprovalMetadata | null {
  if (!metadata || typeof metadata !== "object") return null;
  const m = metadata as Record<string, unknown>;
  if (typeof m.version !== "number" || typeof m.capability !== "string") return null;
  const args = m.arguments && typeof m.arguments === "object" && !Array.isArray(m.arguments)
    ? m.arguments as Record<string, unknown> : null;
  return { kind: String(m.kind ?? ""), version: m.version, capability: m.capability,
    arguments: args, too_large: m.too_large === true,
    reasons: typeof m.reasons === "string" ? m.reasons : null };
}

interface InterruptCardProps {
  interrupt: Interrupt;
  /** The person's answer, once given. */
  answer: InterruptAnswer | null;
  /** While the agent is working. */
  disabled?: boolean;
  onAnswer: (answer: InterruptAnswer) => void;
  className?: string;
}
