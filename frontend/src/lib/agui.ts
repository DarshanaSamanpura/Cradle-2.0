// Chat over AG-UI (CRADLE-DECISIONS.md #112, #113) — every chat goes through here.
//
// One call to `runChat()` is one AG-UI run: the person's new message (or their
// answers to the agent's open questions) posted to the target's endpoint with
// `@ag-ui/client`'s `HttpAgent`, which reads the event stream and checks its order.
// The server keeps the conversation, so only the new message is sent; the thread id
// names the conversation, scoped on the server to the person and the agent.
//
// What a subagent says — the Screen Assistant a buddy consulted (#115) — comes with
// the subagent's name, so the screen shows who is speaking.
//
// A refusal before the stream starts (not permitted, vacant seat, malformed) is an
// `ApiError` with the server's words, for `<Refusal>`. A run that could not go on
// (stopped, out of budget, timed out) ends in `onError` with the agent's words.

import { HttpAgent, type AgentSubscriber, type Interrupt } from "@ag-ui/client";
import { ApiError, toApiError } from "./api";
import type { ChatTarget, InterruptAnswer, ResumeEntry } from "../types/agui";
import type { FillEvent } from "../types/screen";

/** The `context` entry that carries the screen description. */
export const SCREEN_CONTEXT = "cradle.screen";
/** The tool call that fills the open form (CRADLE-DECISIONS.md #100). */
export const FILL_TOOL = "fill_form";

export interface ChatHandlers {
  /** The reply so far, per message — a run may say several things around its tools.
   * `by` names the subagent saying it (the Screen Assistant), absent for the agent. */
  onText: (messageId: string, text: string, by?: string) => void;
  /** What the agent is doing ("Searching documents"), or null when it stops. */
  onActivity?: (status: string | null) => void;
  /** The Screen Assistant filled the open form. */
  onFill?: (fill: FillEvent) => void;
  /** The run ended waiting on the person: approvals and questions, from the inbox. */
  onInterrupts?: (interrupts: Interrupt[]) => void;
  onFinished: () => void;
  /** The run could not go on, in the agent's words. */
  onError: (message: string) => void;
  /** Refused before the stream started — show it with `<Refusal>`. Without this
   * handler the refusal reaches `onError` as text. */
  onRefused?: (error: ApiError) => void;
}

/** What a run asks: a new message, answers to open interrupts, or both. */
export interface ChatAsk {
  text?: string;
  resume?: ResumeEntry[];
}

export interface ChatRun {
  cancel: () => void;
}

/** A new id for a thread, a run or a message. */
export function newId(): string {
  return globalThis.crypto.randomUUID();
}

/** The AG-UI endpoint for `target`. */
export function chatUrl(target: ChatTarget): string {
  if (target.kind === "seat") return `/api/agui/seat/${encodeURIComponent(target.seatId)}`;
  if (target.kind === "buddy") return "/api/agui/buddy";
  return target.kind === "screen" ? "/api/agui/screen" : "/api/agui/agent";
}

/** The resume entry for one answer. */
export function resumeEntry(interruptId: string, answer: InterruptAnswer): ResumeEntry {
  return answer === "later"
    ? { interruptId, status: "cancelled" }
    : { interruptId, status: "resolved", payload: answer };
}

/** Run one turn of a chat with `target` in thread `threadId`. Cancel it on unmount
 * or token change; nothing reaches the handlers after `cancel()`. */
export function runChat(token: string | null, target: ChatTarget, threadId: string,
                        ask: ChatAsk, handlers: ChatHandlers): ChatRun {
  const controller = new AbortController();
  // Set by cancel(): the AbortError it causes, and any event already on its way,
  // must never land on the state of the next run the person starts.
  let intentionallyAborted = false;
  let ended = false;
  const over = (): boolean => ended || intentionallyAborted;
  const once = (end: () => void): void => {
    if (!over()) {
      ended = true;
      end();
    }
  };
  const agent = new HttpAgent({
    url: chatUrl(target), threadId, fetch: refusing,
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (ask.text) agent.setMessages([{ id: newId(), role: "user", content: ask.text }]);
  const screen = target.kind === "screen" || target.kind === "buddy" ? target.screen : undefined;
  const context = screen ? [{ description: SCREEN_CONTEXT, value: JSON.stringify(screen) }] : [];
  agent.runAgent({ runId: newId(), context, resume: ask.resume, abortController: controller },
    subscriber(handlers, over, once))
    .catch((error: unknown) => once(() => {
      if (error instanceof ApiError) {
        if (handlers.onRefused) handlers.onRefused(error);
        else handlers.onError(error.detail);
      } else handlers.onError(error instanceof Error ? error.message : String(error));
    }));
  return {
    cancel: () => {
      intentionallyAborted = true;
      controller.abort();
    },
  };
}

/** `fetch` that turns a refusal before the stream into an `ApiError`. */
async function refusing(url: string, init: RequestInit): Promise<Response> {
  const res = await fetch(url, init);
  if (!res.ok) throw await toApiError(res);
  return res;
}

function subscriber(handlers: ChatHandlers, isOver: () => boolean,
                    once: (end: () => void) => void): AgentSubscriber {
  const texts = new Map<string, string>();
  const subagents = new Map<string, string>();  // subagentRunId → its name
  const live = <T>(call: (p: T) => void) => (p: T): void => {
    if (!isOver()) call(p);
  };
  return {
    onTextMessageContentEvent: live(({ event }) => {
      const text = (texts.get(event.messageId) ?? "") + event.delta;
      texts.set(event.messageId, text);
      const by = event.subagentRunId ? subagents.get(event.subagentRunId) : undefined;
      handlers.onText(event.messageId, text, by);
    }),
    onSubagentStartedEvent: live(({ event }) => {
      subagents.set(event.subagentRunId, event.name);
      handlers.onActivity?.(`${event.name} is answering`);
    }),
    onSubagentFinishedEvent: live(() => handlers.onActivity?.(null)),
    onSubagentErrorEvent: live(() => handlers.onActivity?.(null)),
    onToolCallStartEvent: live(({ event }) => {
      if (event.toolCallName !== FILL_TOOL) handlers.onActivity?.(statusOf(event.metadata));
    }),
    onToolCallEndEvent: live(({ toolCallName, toolCallArgs }) => {
      if (toolCallName !== FILL_TOOL) handlers.onActivity?.(null);
      else if (isFill(toolCallArgs)) handlers.onFill?.(toolCallArgs);
    }),
    onRunFinishedEvent: (params) => once(() => {
      handlers.onActivity?.(null);
      if (params.outcome === "interrupt") handlers.onInterrupts?.(params.interrupts);
      handlers.onFinished();
    }),
    onRunErrorEvent: ({ event }) => once(() => {
      handlers.onActivity?.(null);
      handlers.onError(event.message);
    }),
  };
}

function statusOf(metadata: unknown): string {
  if (metadata && typeof metadata === "object" && "status" in metadata
      && typeof metadata.status === "string") {
    return metadata.status;
  }
  return "Working";
}

function isFill(args: Record<string, unknown>): args is Record<string, unknown> & FillEvent {
  return typeof args.fill_id === "string" && typeof args.form_id === "string"
    && typeof args.fields === "object" && args.fields !== null && !Array.isArray(args.fields);
}
