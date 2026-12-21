// AG-UI event streams as Cradle's server sends them (backend/agent/agui/events.py),
// for tests that mock `fetch`. Responses go through the real `@ag-ui/client`, so its
// own checks of event order run in every test that uses them.

type Event = Record<string, unknown>;

const encoder = new TextEncoder();

/** The run a request asked for: its thread and run ids, the body as sent. */
export interface Asked {
  threadId: string;
  runId: string;
  messages: { id: string; role: string; content: string }[];
  context: { description: string; value: string }[];
  resume?: { interruptId: string; status: string; payload?: unknown }[];
}

export function asked(init: RequestInit | undefined): Asked {
  return JSON.parse(String(init?.body)) as Asked;
}

/** A whole run answering `init`: RUN_STARTED, `events`, then RUN_FINISHED — unless
 * `events` ends the run itself. */
export function run(init: RequestInit | undefined, ...events: Event[]): Response {
  const { threadId, runId } = asked(init);
  const last = events[events.length - 1];
  const ends = last !== undefined && (last.type === "RUN_FINISHED" || last.type === "RUN_ERROR");
  const all = [{ type: "RUN_STARTED", threadId, runId }, ...events,
    ...(ends ? [] : [{ type: "RUN_FINISHED", threadId, runId }])];
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const e of all) controller.enqueue(encoder.encode(`data: ${JSON.stringify(e)}\n\n`));
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

/** One assistant message. */
export function say(messageId: string, ...deltas: string[]): Event[] {
  return [{ type: "TEXT_MESSAGE_START", messageId, role: "assistant" },
    ...deltas.map((delta) => ({ type: "TEXT_MESSAGE_CONTENT", messageId, delta })),
    { type: "TEXT_MESSAGE_END", messageId }];
}

/** A tool the agent used, by name and status only. */
export function tool(toolCallId: string, name: string, status: string): Event[] {
  return [{ type: "TOOL_CALL_START", toolCallId, toolCallName: name, metadata: { status } },
    { type: "TOOL_CALL_END", toolCallId },
    { type: "TOOL_CALL_RESULT", messageId: `r-${toolCallId}`, toolCallId, content: "done",
      role: "tool" }];
}

/** The Screen Assistant's fill: the whole `fill_form` call under its fill id. */
export function fill(body: { fill_id: string; form_id: string; fields: unknown }): Event[] {
  const id = body.fill_id;
  return [{ type: "TOOL_CALL_START", toolCallId: id, toolCallName: "fill_form",
    metadata: { status: "Filling the form" } },
  { type: "TOOL_CALL_ARGS", toolCallId: id, delta: JSON.stringify(body) },
  { type: "TOOL_CALL_END", toolCallId: id },
  { type: "TOOL_CALL_RESULT", messageId: `r-${id}`, toolCallId: id,
    content: "sent to the screen", role: "tool" }];
}

/** A subagent the agent consulted through a tool call (the Screen Assistant a buddy
 * asked, #115): the call, SUBAGENT_STARTED naming it, `events` tagged with the
 * subagent's run id, SUBAGENT_FINISHED, the call's result. */
export function subagent(runId: string, name: string, toolCallId: string,
                         ...events: Event[]): Event[] {
  return [{ type: "TOOL_CALL_START", toolCallId, toolCallName: "ask_screen_assistant",
    metadata: { status: "Asking the Screen Assistant" } },
  { type: "TOOL_CALL_END", toolCallId },
  { type: "SUBAGENT_STARTED", subagentRunId: runId, name, parentToolCallId: toolCallId },
  ...events.map((e) => ({ ...e, subagentRunId: runId })),
  { type: "SUBAGENT_FINISHED", subagentRunId: runId },
  { type: "TOOL_CALL_RESULT", messageId: `r-${toolCallId}`, toolCallId, content: "done",
    role: "tool" }];
}

/** The run ends waiting on the person. */
export function waiting(init: RequestInit | undefined, ...interrupts: Event[]): Event {
  const { threadId, runId } = asked(init);
  return { type: "RUN_FINISHED", threadId, runId, outcome: { type: "interrupt", interrupts } };
}

/** An approval interrupt for releasing a payment run. */
export const APPROVAL: Event = {
  id: "item-1", reason: "confirmation", message: "Releasing a payment run needs approval",
  expiresAt: "2999-01-01T00:00:00Z",
  metadata: { kind: "confirmation", version: 2, capability: "example_payment_run:release",
    arguments: { run_id: "RUN-42" }, reasons: null },
};

export const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
