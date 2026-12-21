import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { isApiError } from "../src/lib/api";
import { INBOX_KEY, useDecideItem, useInbox, useSendMessage, type DecideVars } from "../src/lib/inbox";
import { useAuth } from "../src/store/auth";

const mockFetch = vi.fn();

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function setup() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(queryClient, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { invalidate, wrapper };
}

const sent = (i: number): { path: string; body: unknown } => {
  const [path, init] = mockFetch.mock.calls[i] as [string, RequestInit];
  return { path, body: init.body ? JSON.parse(String(init.body)) : undefined };
};

beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

describe("inbox hooks", () => {
  it("lists open items by default, every state on request", async () => {
    const { wrapper } = setup();
    mockFetch.mockResolvedValue(json({ items: [], next_cursor: null }));
    renderHook(() => useInbox(), { wrapper });
    renderHook(() => useInbox("all"), { wrapper });
    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    expect(mockFetch.mock.calls.map(([p]) => p)).toEqual(
      expect.arrayContaining(["/api/inbox?state=open", "/api/inbox?state=all"]));
  });

  it("approves the version on screen, and refreshes the inbox even when refused", async () => {
    const { invalidate, wrapper } = setup();
    mockFetch.mockResolvedValueOnce(json({ detail: "the proposal is now version 3 — review it before deciding" }, 409));
    const { result } = renderHook(() => useDecideItem("i2"), { wrapper });
    const err = await act(() => result.current.mutateAsync({ decision: "approve", version: 2 }).catch((e: unknown) => e));
    expect(sent(0)).toEqual({ path: "/api/inbox/i2/decision", body: { decision: "approve", version: 2 } });
    expect(isApiError(err) && err.status).toBe(409);
    expect(invalidate.mock.calls.map(([f]) => f?.queryKey)).toEqual(expect.arrayContaining([INBOX_KEY]));
  });

  it("sends a message with the version it was written against", async () => {
    const { wrapper } = setup();
    mockFetch.mockResolvedValueOnce(json({ seq: 3, verdict: null, state: "open" }, 201));
    const { result } = renderHook(() => useSendMessage("i2"), { wrapper });
    await act(() => result.current.mutateAsync({ body: "why this run?", versionSeen: 2 }));
    expect(sent(0)).toEqual({ path: "/api/inbox/i2/messages", body: { body: "why this run?", version_seen: 2 } });
  });

  it("will not compile an approval or correction without a version", () => {
    // @ts-expect-error approve needs the version on screen
    const approve: DecideVars = { decision: "approve" };
    // @ts-expect-error correct needs the version too
    const correct: DecideVars = { decision: "correct", arguments: {} };
    const reject: DecideVars = { decision: "reject" };
    expect([approve, correct, reject]).toHaveLength(3);
  });
});
