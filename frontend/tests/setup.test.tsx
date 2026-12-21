import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { isApiError } from "../src/lib/api";
import { ENTITLEMENTS_KEY } from "../src/lib/entitlements";
import { applyProposals, useApplyProposals, useConverse, useSetupAssistant } from "../src/lib/setup";
import { useAuth } from "../src/store/auth";
import type { SetupProposal } from "../src/types/org";

const mockFetch = vi.fn();
const ok = () => new Response(null, { status: 204 });
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const calls = () => mockFetch.mock.calls.map((call) => {
  const [path, init] = call as [string, RequestInit];
  return `${init.method ?? "GET"} ${path}${init.body ? " " + String(init.body) : ""}`;
});

function wrapper() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(queryClient, "invalidateQueries");
  const Wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { invalidate, Wrapper };
}

beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

const all: SetupProposal[] = [
  { kind: "revoke", capabilities: ["payment_run:release"] },
  { kind: "deadline", hours: 48 },
  { kind: "describe", description: "Order parts when a job needs them." },
  { kind: "subscribe", event_key: "invoice.ingest.succeeded", filter: null, filter_description: null, pile: null, stuck_after_hours: null },
  { kind: "budget", metric: "messages_sent", period: "month", cap: 400, warn_at: 0.8 },
  { kind: "limit", capability: "supplier_message:send", condition: "facts.supplier_on_record", description: "Only to suppliers on record" },
  { kind: "unsubscribe", event_key: "invoice.match.succeeded" },
  { kind: "ask_first", capability: "supplier_message:send", ask: false },
  { kind: "delegate", capabilities: ["invoice:read", "supplier_message:send"] },
  { kind: "limit", capability: "payment_run:prepare", condition: null, description: null },
  { kind: "memory", remember: "Which suppliers answer fast.", never_remember: "Prices — read them.", link_to: "",
    look_first: "", links: [], missing: [] },
];

describe("applyProposals", () => {
  it("applies each kind through the seat's own endpoint, in a safe order", async () => {
    mockFetch.mockImplementation(() => Promise.resolve(ok()));
    const result = await applyProposals("s1", all, "tok");
    expect(result.failed).toBeNull();
    expect(result.applied).toHaveLength(all.length);
    const base = "/api/org/agents/s1";
    expect(calls()).toEqual([
      `PUT ${base}/description {"description":"Order parts when a job needs them."}`,
      `PUT ${base}/memory {"remember":"Which suppliers answer fast.","never_remember":"Prices — read them.","link_to":"","look_first":""}`,
      `PUT ${base}/delegations/invoice%3Aread`,
      `PUT ${base}/delegations/supplier_message%3Asend`,
      `PUT ${base}/delegations/supplier_message%3Asend/condition {"condition":"facts.supplier_on_record","description":"Only to suppliers on record"}`,
      `DELETE ${base}/delegations/payment_run%3Aprepare/condition`,
      `PUT ${base}/delegations/supplier_message%3Asend/preauthorized {"preauthorized":true}`,
      `DELETE ${base}/subscriptions/invoice.match.succeeded`,
      `POST ${base}/subscriptions {"event_key":"invoice.ingest.succeeded","filter":null,"filter_description":null,"pile":null,"stuck_after_hours":null}`,
      `PUT ${base}/budgets/messages_sent/month {"cap":400,"warn_at":0.8}`,
      `PUT ${base}/deadline {"hours":48}`,
      `DELETE ${base}/delegations/payment_run%3Arelease`,
    ]);
  });

  it("stops at the first refusal and says what did apply", async () => {
    mockFetch.mockResolvedValueOnce(json({ detail: "cannot delegate payroll:run: the seat above does not hold it" }, 403));
    const result = await applyProposals("s1", [
      { kind: "deadline", hours: 24 },
      { kind: "delegate", capabilities: ["invoice:read"] },
      { kind: "budget", metric: "payment_total", period: "week", cap: 1, warn_at: 0.8 },
    ], "tok");
    expect(result.applied.map((p) => p.kind)).toEqual([]);  // delegate runs first, and was refused…
    expect(result.failed?.proposal.kind).toBe("delegate");
    expect(mockFetch).toHaveBeenCalledTimes(1);              // …so nothing after it was tried
    mockFetch.mockReset();
    mockFetch.mockResolvedValueOnce(ok()).mockResolvedValueOnce(json({ detail: "a budget's cap must be more than zero" }, 422));
    const second = await applyProposals("s1", [
      { kind: "budget", metric: "payment_total", period: "week", cap: 0, warn_at: 0.8 },
      { kind: "delegate", capabilities: ["invoice:read"] },
    ], "tok");
    expect(second.applied.map((p) => p.kind)).toEqual(["delegate"]);
    expect(isApiError(second.failed?.error) && second.failed?.error.status).toBe(422);
  });
});

describe("setup hooks", () => {
  it("asks whether an assistant is installed, and sends the whole conversation", async () => {
    const { Wrapper } = wrapper();
    mockFetch.mockResolvedValueOnce(json({ installed: true }));
    const status = renderHook(() => useSetupAssistant(), { wrapper: Wrapper });
    await waitFor(() => expect(status.result.current.data).toEqual({ installed: true }));
    mockFetch.mockResolvedValueOnce(json({ text: "What should it do?", suggestions: [], proposal: null }));
    const talk = renderHook(() => useConverse("s1"), { wrapper: Wrapper });
    const turns = [{ speaker: "person" as const, text: "chase suppliers" }];
    expect((await act(() => talk.result.current.mutateAsync(turns))).text).toBe("What should it do?");
    expect(calls()[1]).toBe(`POST /api/org/agents/s1/conversation ${JSON.stringify({ turns })}`);
  });

  it("sends the cards already accepted, so the assistant does not offer them again", async () => {
    const { Wrapper } = wrapper();
    mockFetch.mockResolvedValueOnce(json({ text: "Anything else?", suggestions: [], proposal: null }));
    const talk = renderHook(() => useConverse("s1"), { wrapper: Wrapper });
    const turns = [{ speaker: "person" as const, text: "and?" }];
    const pending: SetupProposal[] = [{ kind: "delegate", capabilities: ["invoice:read"] }];
    await act(() => talk.result.current.mutateAsync({ turns, pending }));
    expect(calls()[0]).toBe(`POST /api/org/agents/s1/conversation ${JSON.stringify({ turns, pending })}`);
  });

  it("refreshes access even when a later proposal was refused — the earlier ones applied", async () => {
    const { invalidate, Wrapper } = wrapper();
    mockFetch.mockResolvedValueOnce(ok()).mockResolvedValueOnce(json({ detail: "no" }, 403));
    const { result } = renderHook(() => useApplyProposals("s1"), { wrapper: Wrapper });
    const outcome = await act(() => result.current.mutateAsync([
      { kind: "delegate", capabilities: ["invoice:read"] }, { kind: "deadline", hours: 0 }]));
    expect(outcome.failed?.proposal.kind).toBe("deadline");
    expect(invalidate.mock.calls.map(([f]) => f?.queryKey)).toEqual(
      expect.arrayContaining([ENTITLEMENTS_KEY, ["org"]]));
  });
});
