// lib/agui.ts — one chat turn as one AG-UI run (CRADLE-DECISIONS.md #112, #113),
// through the real @ag-ui/client against mocked server streams.

import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../src/lib/api";
import { type ChatHandlers, chatUrl, resumeEntry, runChat } from "../src/lib/agui";
import { APPROVAL, asked, fill, json, run, say, tool, waiting } from "./agui-stream";

const mockFetch = vi.fn();

beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
});

function recorder(): ChatHandlers & { log: unknown[]; done: Promise<void> } {
  let finish = (): void => undefined;
  const done = new Promise<void>((resolve) => { finish = resolve; });
  const log: unknown[] = [];
  return {
    log, done,
    onText: (id, text) => log.push(["text", id, text]),
    onActivity: (status) => log.push(["activity", status]),
    onFill: (f) => log.push(["fill", f]),
    onInterrupts: (i) => log.push(["interrupts", i.map((x) => x.id)]),
    onFinished: () => { log.push(["finished"]); finish(); },
    onError: (m) => { log.push(["error", m]); finish(); },
    onRefused: (e) => { log.push(["refused", e.status, e.detail]); finish(); },
  };
}

describe("runChat", () => {
  it("posts only the new message to the target's endpoint, with the token and thread", async () => {
    mockFetch.mockImplementation((_url: string, init: RequestInit) =>
      Promise.resolve(run(init, ...say("a1", "Hello", " there"))));
    const h = recorder();
    runChat("tok", { kind: "seat", seatId: "seat 1" }, "thread-1", { text: "hi" }, h);
    await h.done;

    const [url, init] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/agui/seat/seat%201");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer tok");
    const body = asked(init);
    expect(body.threadId).toBe("thread-1");
    expect(body.messages.map((m) => [m.role, m.content])).toEqual([["user", "hi"]]);
    expect(body.context).toEqual([]);
    expect(h.log).toEqual([["text", "a1", "Hello"], ["text", "a1", "Hello there"],
      ["activity", null], ["finished"]]);
  });

  it("sends the screen as context to the Screen Assistant", async () => {
    mockFetch.mockImplementation((_url: string, init: RequestInit) => Promise.resolve(run(init)));
    const h = recorder();
    runChat(null, { kind: "screen", screen: { page: "/estimates/12" } }, "t", { text: "?" }, h);
    await h.done;
    const [url, init] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/agui/screen");
    expect(new Headers(init.headers).get("Authorization")).toBeNull();
    expect(asked(init).context).toEqual([
      { description: "cradle.screen", value: JSON.stringify({ page: "/estimates/12" }) }]);
  });

  it("reports what the agent is doing, and a fill as a fill", async () => {
    const filled = { fill_id: "f1", form_id: "estimate",
      fields: { labour_hours: { value: 1.5, source: "the labour list" } } };
    mockFetch.mockImplementation((_url: string, init: RequestInit) => Promise.resolve(run(init,
      ...tool("c1", "search_documents", "Searching documents"), ...fill(filled))));
    const h = recorder();
    runChat(null, { kind: "agent" }, "t", { text: "fill it" }, h);
    await h.done;
    expect(h.log).toEqual([["activity", "Searching documents"], ["activity", null],
      ["fill", filled], ["activity", null], ["finished"]]);
  });

  it("ends with the interrupts the run is waiting on", async () => {
    mockFetch.mockImplementation((_url: string, init: RequestInit) =>
      Promise.resolve(run(init, ...say("a1", "It needs your approval."),
        waiting(init, APPROVAL))));
    const h = recorder();
    runChat("tok", { kind: "seat", seatId: "s1" }, "t", { text: "release it" }, h);
    await h.done;
    expect(h.log.slice(-2)).toEqual([["interrupts", ["item-1"]], ["finished"]]);
  });

  it("sends the answers as resume, with no message when there is none", async () => {
    mockFetch.mockImplementation((_url: string, init: RequestInit) => Promise.resolve(run(init)));
    const h = recorder();
    const resume = [resumeEntry("item-1", { decision: "approve", version: 2 }),
      resumeEntry("item-2", "later")];
    runChat("tok", { kind: "seat", seatId: "s1" }, "t", { resume }, h);
    await h.done;
    const body = asked((mockFetch.mock.calls[0] as [string, RequestInit])[1]);
    expect(body.messages).toEqual([]);
    expect(body.resume).toEqual([
      { interruptId: "item-1", status: "resolved", payload: { decision: "approve", version: 2 } },
      { interruptId: "item-2", status: "cancelled" }]);
  });

  it("a run that cannot go on ends in the agent's words", async () => {
    mockFetch.mockImplementation((_url: string, init: RequestInit) => Promise.resolve(run(init,
      ...say("a1", "Partly"), { type: "RUN_ERROR", message: "I am stopped.", code: "stopped" })));
    const h = recorder();
    runChat(null, { kind: "agent" }, "t", { text: "hi" }, h);
    await h.done;
    expect(h.log.slice(-1)).toEqual([["error", "I am stopped."]]);
  });

  it("a refusal before the stream is the server's ApiError", async () => {
    mockFetch.mockResolvedValue(json({ detail: "you do not manage this seat" }, 403));
    const h = recorder();
    runChat("tok", { kind: "seat", seatId: "s1" }, "t", { text: "hi" }, h);
    await h.done;
    expect(h.log).toEqual([["refused", 403, "you do not manage this seat"]]);
  });

  it("without onRefused a refusal arrives as text", async () => {
    mockFetch.mockResolvedValue(json({ detail: "no" }, 403));
    const h = recorder();
    runChat("tok", { kind: "seat", seatId: "s1" }, "t", { text: "hi" },
      { ...h, onRefused: undefined });
    await h.done;
    expect(h.log).toEqual([["error", "no"]]);
  });

  it("nothing reaches the handlers after cancel()", async () => {
    let release: (r: Response) => void = () => undefined;
    mockFetch.mockImplementation(() => new Promise<Response>((resolve) => { release = resolve; }));
    const h = recorder();
    const turn = runChat(null, { kind: "agent" }, "t", { text: "hi" }, h);
    turn.cancel();
    const init = { body: JSON.stringify({ threadId: "t", runId: "r" }) };
    release(run(init, ...say("a1", "late")));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(h.log).toEqual([]);
  });
});

describe("helpers", () => {
  it("names each target's endpoint", () => {
    expect(chatUrl({ kind: "agent" })).toBe("/api/agui/agent");
    expect(chatUrl({ kind: "screen", screen: { page: "/" } })).toBe("/api/agui/screen");
  });

  it("is an ApiError", () => {
    expect(new ApiError(403, "x")).toBeInstanceOf(Error);
  });
});
