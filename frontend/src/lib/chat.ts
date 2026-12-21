// A chat with one agent, as React state (CRADLE-DECISIONS.md #112, #113): the
// messages, what the agent is doing now, and the questions it is waiting on. Both
// the chat page and the Assistant panel use it; transport is `lib/agui.ts`.
//
// When a run ends waiting on the person, each interrupt shows as a card. The
// answers go back together, in one run, once every card has one — "Later" is an
// answer. Sending a new message instead answers the cards still open "later":
// AG-UI requires every open interrupt to be answered before new input.

import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { type ChatAsk, type ChatHandlers, type ChatRun, newId, resumeEntry, runChat } from "./agui";
import { useAuth } from "../store/auth";
import type { ChatTarget, Interrupt, InterruptAnswer } from "../types/agui";
import type { FillEvent } from "../types/screen";

export type ChatItem =
  /** `by`: another agent the chat's agent asked, speaking here — the Screen Assistant. */
  | { id: string; kind: "person" | "agent" | "error"; text: string; by?: string }
  | { id: string; kind: "refused"; error: unknown }
  | { id: string; kind: "waiting"; interrupt: Interrupt; answer: InterruptAnswer | null };

export type Waiting = Extract<ChatItem, { kind: "waiting" }>;

export interface UseChat<E extends { id: string }> {
  items: (ChatItem | E)[];
  /** What the agent is doing now ("Searching documents"), while it works. */
  activity: string | null;
  busy: boolean;
  send: (text: string) => void;
  /** Answer one card; the answers go once every open card has one. */
  answer: (interruptId: string, answer: InterruptAnswer) => void;
  add: (item: E) => void;
  update: (id: string, change: (item: ChatItem | E) => ChatItem | E) => void;
}

export interface ChatOptions {
  /** The Screen Assistant filled the open form — the panel shows it. */
  onFill?: (fill: FillEvent) => void;
}

/** A chat with whoever `target()` names when a message is sent (the panel's target
 * carries the screen as it is then). One thread per mounted chat. */
export function useChat<E extends { id: string } = never>(
  target: () => ChatTarget, options: ChatOptions = {},
): UseChat<E> {
  const token = useAuth((s) => s.token);
  const [items, setItems] = useState<(ChatItem | E)[]>([]);
  const [activity, setActivity] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const thread = useRef(newId());
  const run = useRef<ChatRun | null>(null);
  const itemsRef = useRef(items);
  itemsRef.current = items;

  useEffect(() => () => run.current?.cancel(), [token]);

  const add = useCallback((item: ChatItem | E) => setItems((prev) => [...prev, item]), []);
  const update = useCallback((id: string, change: (item: ChatItem | E) => ChatItem | E) =>
    setItems((prev) => prev.map((i) => (i.id === id ? change(i) : i))), []);

  const start = useCallback((ask: ChatAsk) => {
    setBusy(true);
    run.current = runChat(token, target(), thread.current, ask, handlers(
      { add, setItems, setActivity, setBusy }, options.onFill));
  }, [token, target, add, options.onFill]);

  const send = useCallback((text: string) => {
    const open = openCards(itemsRef.current);
    open.filter((w) => w.answer === null).forEach((w) => update(w.id, answered("later")));
    add({ id: newId(), kind: "person", text });
    start({ text, resume: open.length ? open.map((w) =>
      resumeEntry(w.interrupt.id, w.answer ?? "later")) : undefined });
  }, [add, update, start]);

  const answer = useCallback((interruptId: string, given: InterruptAnswer) => {
    const open = openCards(itemsRef.current).map((w) =>
      (w.interrupt.id === interruptId ? { ...w, answer: given } : w));
    open.forEach((w) => update(w.id, answered(w.answer)));
    if (open.every((w) => w.answer !== null)) {
      start({ resume: open.map((w) => resumeEntry(w.interrupt.id, w.answer ?? "later")) });
    }
  }, [update, start]);

  return { items, activity, busy, send, answer, add, update };
}

export function isWaiting(item: { id: string }): item is Waiting {
  return "kind" in item && item.kind === "waiting";
}

/** A card, answered. */
function answered<T extends { id: string }>(answer: InterruptAnswer | null): (item: T) => T {
  return (item) => (isWaiting(item) ? { ...item, answer } : item);
}

/** The cards of the last run that ended waiting — the ones a resume must answer. */
function openCards(items: { id: string }[]): Waiting[] {
  const last: Waiting[] = [];
  for (const item of items) {
    if ("kind" in item && item.kind === "person") last.length = 0;
    if (isWaiting(item)) last.push(item);
  }
  return last.some((w) => w.answer === null) ? last : [];
}

interface Setters<E> {
  add: (item: ChatItem | E) => void;
  setItems: (change: (prev: (ChatItem | E)[]) => (ChatItem | E)[]) => void;
  setActivity: (status: string | null) => void;
  setBusy: (busy: boolean) => void;
}

function handlers<E extends { id: string }>(s: Setters<E>,
                                            onFill?: (fill: FillEvent) => void): ChatHandlers {
  const said = new Map<string, string>();  // the server's message id → ours
  // The run's last events and its end can arrive in one read; flushSync commits the
  // end at once, so the composer never stays disabled after the reply is in.
  const end = (last?: ChatItem): void => flushSync(() => {
    s.setBusy(false);
    s.setActivity(null);
    if (last) s.add(last);
  });
  return {
    onText: (messageId, text, by) => {
      const id = said.get(messageId) ?? newId();
      const known = said.has(messageId);
      said.set(messageId, id);
      s.setItems((prev) => (known ? prev.map((i) => (i.id === id ? { ...i, text } : i))
        : [...prev, by ? { id, kind: "agent", text, by } : { id, kind: "agent", text }]));
    },
    onActivity: s.setActivity,
    onFill,
    onInterrupts: (interrupts) => interrupts.forEach((interrupt) =>
      s.add({ id: newId(), kind: "waiting", interrupt, answer: null })),
    onFinished: () => end(),
    onError: (text) => end({ id: newId(), kind: "error", text }),
    onRefused: (error) => end({ id: newId(), kind: "refused", error }),
  };
}
