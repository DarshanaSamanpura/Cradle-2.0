import { type FormEvent, type ReactElement, useCallback, useState } from "react";
import { InterruptCard } from "../components/InterruptCard";
import { Refusal } from "../components/Refusal";
import type { Health } from "../lib/api";
import { type ChatItem, useChat } from "../lib/chat";
import { useCan, useEntitlements } from "../lib/entitlements";
import { usePagedList } from "../lib/paging";
import { useAuth } from "../store/auth";
import type { ChatTarget } from "../types/agui";
import type { AgentSeat } from "../types/org";

/**
 * The chat page (CRADLE-DECISIONS.md #112). Every chat names who it is with: the
 * single-user starter's one agent, or — with an organization — the person's own
 * buddy by default (`buddy:chat`, #114), or one of the agent seats they manage,
 * chosen here. What an agent is waiting on shows as a card answered in place (#113).
 */
export default function Chat({ health }: { health: Health }): ReactElement {
  const clear = useAuth((s) => s.clear);
  const userEmail = useAuth((s) => s.email);
  return (
    <div className="h-full flex flex-col max-w-3xl mx-auto">
      <header className="flex items-center justify-between p-4 border-b border-gray-200 bg-white">
        <div>
          <h1 className="font-semibold">{health.agent}</h1>
          <p className="text-xs text-gray-500">{health.fabric_strategy}</p>
        </div>
        {userEmail && (
          <div className="text-xs text-gray-500 flex items-center gap-3">
            <span>{userEmail}</span>
            <button onClick={clear} className="text-cradle-700 underline" aria-label="sign out">
              Sign out
            </button>
          </div>
        )}
      </header>
      {health.fabric_strategy === "per-user" ? <SeatChat /> : <Conversation target={AGENT} />}
    </div>
  );
}

const AGENT: ChatTarget = { kind: "agent" };

/** What the chat page offers in place of an agent seat's id: the person's buddy. */
const BUDDY = "buddy";

/** Chat with the person's own buddy, or one of the agent seats they manage. */
function SeatChat(): ReactElement {
  const entitlements = useEntitlements();
  const mayAskBuddy = useCan("buddy:chat");
  const seats = usePagedList<AgentSeat>(["chat-agent-seats"], "/api/org/agents");
  const [chosen, setChosen] = useState<string | null>(null);
  if (seats.query.isPending || entitlements.isPending) {
    return <p className="p-4 text-sm text-gray-400">Loading…</p>;
  }
  if (seats.query.error) return <Refusal error={seats.query.error} className="m-4" />;
  const seatId = chosen ?? (mayAskBuddy ? BUDDY : seats.items[0]?.id ?? null);
  if (seatId === null) {
    return (
      <p className="p-4 text-sm text-gray-500">
        You have no agent to chat with yet. Chat goes to one of your agent seats.
      </p>
    );
  }
  return (
    <>
      <label className="flex items-center gap-2 px-4 pt-3 text-sm">
        <span className="text-gray-500">Chat with</span>
        <select aria-label="agent" value={seatId} onChange={(e) => setChosen(e.target.value)}
          className="rounded-md border border-gray-300 px-2 py-1">
          {mayAskBuddy && <option value={BUDDY}>Your assistant</option>}
          {seats.items.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}
        </select>
      </label>
      <Conversation key={seatId}
        target={seatId === BUDDY ? { kind: "buddy" } : { kind: "seat", seatId }} />
    </>
  );
}

function Conversation({ target }: { target: ChatTarget }): ReactElement {
  const chosen = useCallback(() => target, [target]);
  const chat = useChat(chosen);
  const [input, setInput] = useState("");

  function send(e: FormEvent): void {
    e.preventDefault();
    const text = input.trim();
    if (!text || chat.busy) return;
    chat.send(text);
    setInput("");
  }

  return (
    <>
      <div className="flex-1 overflow-y-auto p-4 space-y-3" data-testid="messages">
        {chat.items.length === 0 && (
          <div className="text-sm text-gray-400 text-center mt-8">
            Say something to get started.
          </div>
        )}
        {chat.items.map((item) => (
          <Item key={item.id} item={item} busy={chat.busy}
            onAnswer={(answer) => item.kind === "waiting"
              && chat.answer(item.interrupt.id, answer)} />
        ))}
        {chat.activity && (
          <p role="status" className="text-xs text-gray-500">{chat.activity}…</p>
        )}
      </div>

      <form onSubmit={send} className="p-4 border-t border-gray-200 bg-white flex gap-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a message..."
          disabled={chat.busy}
          className="flex-1 rounded-md border border-gray-300 px-3 py-2 disabled:bg-gray-50"
          aria-label="message"
        />
        <button
          type="submit"
          disabled={chat.busy || !input.trim()}
          className="rounded-md bg-cradle-500 hover:bg-cradle-700 text-white px-4 disabled:opacity-50"
        >
          Send
        </button>
      </form>
    </>
  );
}

function Item({ item, busy, onAnswer }: { item: ChatItem; busy: boolean;
  onAnswer: Parameters<typeof InterruptCard>[0]["onAnswer"] }): ReactElement {
  if (item.kind === "refused") return <Refusal error={item.error} />;
  if (item.kind === "waiting") {
    return <InterruptCard interrupt={item.interrupt} answer={item.answer} disabled={busy}
      onAnswer={onAnswer} />;
  }
  const cls =
    item.kind === "person"
      ? "bg-cradle-50 text-ink ml-12"
      : item.kind === "agent"
        ? "bg-white border border-gray-200 mr-12"
        : "bg-red-50 text-red-700 border border-red-200";
  return (
    <div className={`rounded-xl p-3 text-sm whitespace-pre-wrap ${cls}`}>
      {item.kind === "agent" && item.by && (
        <p className="text-xs font-medium text-gray-500 mb-1">{item.by}</p>
      )}
      {item.text || <span className="opacity-40">…</span>}
    </div>
  );
}
