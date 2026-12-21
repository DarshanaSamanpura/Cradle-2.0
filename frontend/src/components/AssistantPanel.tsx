import { type FormEvent, type ReactElement, useCallback, useRef, useState } from "react";
import { AgentIcon } from "./AgentIcon";
import { InterruptCard } from "./InterruptCard";
import { Refusal } from "./Refusal";
import { Button } from "./ui/Button";
import { Textarea } from "./ui/Textarea";
import { newId } from "../lib/agui";
import { useChat } from "../lib/chat";
import { useCan } from "../lib/entitlements";
import { useOpenForm, useScreen } from "../lib/screen";
import { cn } from "../lib/utils";
import type { ChatTarget } from "../types/agui";
import type { FillEvent, ScreenDescription, ScreenValue } from "../types/screen";

interface FillItem {
  id: string;
  kind: "fill";
  fill: FillEvent;
  labels: Record<string, string>;
  applied: boolean;
  undone: boolean;
  undoError: unknown;
}

function shown(value: ScreenValue): string {
  return value === null || value === "" ? "(empty)" : String(value);
}

/**
 * The Assistant panel: always on, collapsible, about the screen the person is on
 * (CRADLE-DECISIONS.md #99–#102), over AG-UI (#112). A person holding `buddy:chat`
 * talks to their own buddy, which asks the Screen Assistant when the question is
 * about this screen — its answers labelled "Screen Assistant", its fills the same
 * (#114, #115); anyone else talks to the Screen Assistant directly. Each message
 * carries the current screen's description; nothing is sent on its own. On a
 * declared form it may fill it — each value shown with where it came from, and an
 * Undo. What the buddy waits on shows as a card. A refusal (not set up, turned off,
 * not permitted) is shown in the server's words; a stopped assistant says so.
 */
export function AssistantPanel({ className, defaultOpen = false, title = "Assistant" }:
  AssistantPanelProps): ReactElement {
  const registry = useScreen();
  const form = useOpenForm();
  const [open, setOpen] = useState(defaultOpen);
  const [input, setInput] = useState("");
  // The screen as it was sent, for the labels of what the assistant fills.
  const asked = useRef<ScreenDescription>({ page: window.location.pathname });
  const viaBuddy = useCan("buddy:chat");
  const target = useCallback((): ChatTarget => {
    asked.current = registry.describe() ?? { page: window.location.pathname };
    return viaBuddy ? { kind: "buddy", screen: asked.current }
      : { kind: "screen", screen: asked.current };
  }, [registry, viaBuddy]);
  const filled = useRef<(fill: FillEvent) => void>(() => undefined);
  const onFill = useCallback((fill: FillEvent) => filled.current(fill), []);
  const chat = useChat<FillItem>(target, { onFill });
  filled.current = (fill) => {
    const labels = Object.fromEntries((asked.current.form?.fields ?? [])
      .map((f) => [f.name, f.label || f.name]));
    chat.add({ id: newId(), kind: "fill", fill, labels, applied: registry.applyFill(fill),
      undone: false, undoError: null });
  };
  const patch = (id: string, change: Partial<FillItem>): void =>
    chat.update(id, (m) => (m.kind === "fill" ? { ...m, ...change } : m));

  function send(e: FormEvent): void {
    e.preventDefault();
    const text = input.trim();
    if (!text || chat.busy) return;
    chat.send(text);
    setInput("");
  }

  async function undo(message: FillItem): Promise<void> {
    const formNow = registry.openForm();
    if (formNow === null || formNow.id !== message.fill.form_id) return;
    const error = await formNow.undo(message.fill.fill_id);
    patch(message.id, error === null ? { undone: true, undoError: null } : { undoError: error });
  }

  return (
    <aside aria-label={title} className={cn(
      "flex flex-col border-l border-[var(--ds-border)] bg-[var(--ds-surface)]",
      open ? "w-full md:w-96" : "w-auto", className)}>
      <div className="flex items-center justify-between gap-2 p-3">
        <span className="flex items-center gap-2 font-medium">
          <AgentIcon />
          {title}
        </span>
        <Button type="button" variant="ghost" size="sm" aria-expanded={open}
          onClick={() => setOpen((o) => !o)}>
          {open ? "Hide" : "Show"}
        </Button>
      </div>
      {open && (
        <>
          <p className="px-3 text-sm text-[var(--ds-text-muted)]">
            {form ? `I can fill "${form.title}" when you ask, or help with this screen.`
              : "Ask how to do something here."}
            {viaBuddy && " Your own assistant answers, and asks the Screen Assistant about this screen."}
          </p>
          <div role="log" aria-live="polite" className="flex-1 space-y-2 overflow-y-auto p-3">
            {chat.items.map((m) => (
              <div key={m.id}>
                {m.kind === "refused" ? <Refusal error={m.error} />
                  : m.kind === "fill" ? <FillNote message={m} onUndo={() => void undo(m)} />
                    : m.kind === "waiting" ? (
                      <InterruptCard interrupt={m.interrupt} answer={m.answer}
                        disabled={chat.busy}
                        onAnswer={(answer) => chat.answer(m.interrupt.id, answer)} />
                    ) : (
                      <>
                        {m.kind === "agent" && m.by && (
                          <p className="text-xs font-medium text-[var(--ds-text-muted)]">{m.by}</p>
                        )}
                        <p className={cn("whitespace-pre-wrap text-sm",
                          m.kind === "person" && "text-right",
                          m.kind === "error" && "text-[var(--ds-error)]")}>
                          {m.text}
                        </p>
                      </>
                    )}
              </div>
            ))}
            {chat.activity && (
              <p role="status" className="text-xs text-[var(--ds-text-muted)]">
                {chat.activity}…
              </p>
            )}
          </div>
          <form onSubmit={send} className="flex gap-2 p-3">
            <Textarea aria-label="Message to the assistant" rows={2} value={input}
              onChange={(e) => setInput(e.target.value)} className="flex-1" />
            <Button type="submit" disabled={chat.busy || !input.trim()}>Send</Button>
          </form>
        </>
      )}
    </aside>
  );
}

function FillNote({ message, onUndo }: { message: FillItem; onUndo: () => void }): ReactElement {
  const entries = Object.entries(message.fill.fields);
  return (
    <div className="rounded-[var(--ds-radius)] bg-[var(--ds-fill)] p-2 text-sm">
      <p>{message.undone ? "Undone — the form is back as it was."
        : message.applied ? "I filled the form. Check it before you save:"
          : "I filled a form that is no longer open."}</p>
      <ul className="mt-1 space-y-0.5">
        {entries.map(([name, f]) => (
          <li key={name}>
            {message.labels[name] ?? name}: {shown(f.value)}{" "}
            <span className="text-[var(--ds-text-muted)]">— from {f.source}</span>
          </li>
        ))}
      </ul>
      {message.applied && !message.undone && (
        <Button type="button" variant="outline" size="sm" className="mt-2" onClick={onUndo}>
          Undo fill
        </Button>
      )}
      <Refusal error={message.undoError} className="mt-2" />
    </div>
  );
}

interface AssistantPanelProps {
  className?: string;
  defaultOpen?: boolean;
  /** The panel's name on screen. */
  title?: string;
}
