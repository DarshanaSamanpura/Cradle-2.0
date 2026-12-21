import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { pagePath, usePagedList } from "../src/lib/paging";
import { useAuth } from "../src/store/auth";

const mockFetch = vi.fn();

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
}

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

describe("pagePath", () => {
  it("adds the list's parameters and the cursor, leaving out empty ones", () => {
    expect(pagePath("/api/admin/principals")).toBe("/api/admin/principals");
    expect(pagePath("/api/admin/principals", { q: "ann", limit: 20, state: undefined }, "c1"))
      .toBe("/api/admin/principals?q=ann&limit=20&cursor=c1");
    expect(pagePath("/api/inbox", { q: "" }, null)).toBe("/api/inbox");
  });
});

describe("usePagedList", () => {
  it("follows next_cursor and gathers every page's items", async () => {
    mockFetch
      .mockResolvedValueOnce(json({ items: [{ id: "a" }, { id: "b" }], next_cursor: "c1", total: 3 }))
      .mockResolvedValueOnce(json({ items: [{ id: "c" }], next_cursor: null }));
    const { result } = renderHook(
      () => usePagedList<{ id: string }>(["people"], "/api/admin/principals", { q: "x" }), { wrapper });

    await waitFor(() => expect(result.current.items).toHaveLength(2));
    expect(result.current.total).toBe(3);
    expect(result.current.hasMore).toBe(true);
    act(() => result.current.loadMore());
    await waitFor(() => expect(result.current.items.map((i) => i.id)).toEqual(["a", "b", "c"]));
    expect(result.current.hasMore).toBe(false);
    expect(mockFetch.mock.calls.map(([p]) => p)).toEqual([
      "/api/admin/principals?q=x", "/api/admin/principals?q=x&cursor=c1"]);
  });
});
