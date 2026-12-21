import { useId, useState, type ReactElement } from "react";
import { Button } from "./ui/Button";
import { Label } from "./ui/Label";
import { Textarea } from "./ui/Textarea";
import { Refusal } from "./Refusal";
import { EMPTY_MEMORY, MEMORY_PARTS, MEMORY_PART_MAX, useDraftMemory, useSetMemory } from "../lib/memory";
import { useSetupAssistant } from "../lib/setup";
import { cn } from "../lib/utils";
import type { MemoryInstructions } from "../types/org";

/**
 * An agent seat's memory instructions on its page (CRADLE-DECISIONS.md #106): the
 * four parts under the headings the agent reads them under, Suggest — the setup
 * assistant's draft, filled in place for the person to edit, saved nowhere — and
 * Save. Until any are agreed it says what the agent does meanwhile.
 *
 * `memory` is the seat's saved `memory` (`AgentSeat.memory`); give the field
 * `key={seat.id}` so another seat starts afresh. `editable` is the page's
 * `useCan("org_agent:set_memory")` — the server checks again either way.
 */
export function MemoryField({ seatId, memory, editable = true, className }: MemoryFieldProps): ReactElement {
  const [parts, setParts] = useState<MemoryInstructions>(memory ?? EMPTY_MEMORY);
  const [note, setNote] = useState<string | null>(null);
  const [missing, setMissing] = useState<string[]>([]);
  const assistant = useSetupAssistant();
  const draft = useDraftMemory(seatId);
  const save = useSetMemory(seatId);
  const id = useId();
  const saved = memory ?? EMPTY_MEMORY;
  const changed = MEMORY_PARTS.some(({ key }) => parts[key] !== saved[key]);

  function suggest(): void {
    save.reset();
    draft.mutate(undefined, {
      onSuccess: (reply) => {
        if (reply.draft) {
          const { remember, never_remember, link_to, look_first, missing: needed } = reply.draft;
          setParts({ remember, never_remember, link_to, look_first });
          setMissing(needed);
          setNote("Suggested — check and edit each part, then save. Nothing is saved yet.");
        } else {
          setMissing([]);
          setNote(reply.text);
        }
      },
    });
  }

  function submit(): void {
    draft.reset();
    save.mutate(parts, {
      onSuccess: (result) => { setParts(result.memory ?? EMPTY_MEMORY); setNote(null); setMissing([]); },
    });
  }

  return (
    <section aria-labelledby={`${id}-title`} className={cn("flex flex-col gap-3", className)}>
      <h3 id={`${id}-title`} className="text-base font-semibold">What it remembers</h3>
      {memory === null && !changed && (
        <p className="text-sm text-[var(--ds-text-muted)]">
          No memory instructions are agreed yet. Until they are, it remembers only what its job plainly
          needs and asks you what to keep.
        </p>
      )}
      {MEMORY_PARTS.map(({ key, heading }) => (
        <div key={key} className="flex flex-col gap-1">
          <Label htmlFor={`${id}-${key}`}>{heading}</Label>
          <Textarea id={`${id}-${key}`} rows={3} maxLength={MEMORY_PART_MAX} value={parts[key]}
            readOnly={!editable} onChange={(e) => setParts({ ...parts, [key]: e.target.value })} />
        </div>
      ))}
      {note && <p role="status" className="text-sm text-[var(--ds-text-muted)]">{note}</p>}
      {missing.length > 0 && (
        <p className="text-sm text-[var(--ds-text-muted)]">
          It would also link to {missing.join(", ")}, which this system does not offer yet — ask your developer.
        </p>
      )}
      <Refusal error={draft.error ?? save.error} />
      {editable && (
        <div className="flex gap-2">
          {assistant.data?.installed && (
            <Button type="button" variant="outline" onClick={suggest} disabled={draft.isPending}>
              {draft.isPending ? "Suggesting…" : "Suggest"}
            </Button>
          )}
          <Button type="button" onClick={submit} disabled={!changed || save.isPending}>
            {save.isPending ? "Saving…" : "Save"}
          </Button>
        </div>
      )}
    </section>
  );
}

interface MemoryFieldProps {
  seatId: string;
  memory: MemoryInstructions | null;
  editable?: boolean;
  className?: string;
}
