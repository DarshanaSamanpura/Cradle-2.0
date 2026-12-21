import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ApiError } from "../src/lib/api";
import { useAccessMutation } from "../src/lib/access";
import { ENTITLEMENTS_KEY } from "../src/lib/entitlements";
import { useAuth } from "../src/store/auth";

function setup() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(queryClient, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { invalidate, wrapper };
}

beforeEach(() => {
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

describe("useAccessMutation", () => {
  it("passes the token, then refreshes entitlements and the screen's own keys", async () => {
    const { invalidate, wrapper } = setup();
    const fn = vi.fn().mockResolvedValue(undefined);
    const onSuccess = vi.fn();
    const { result } = renderHook(
      () => useAccessMutation((group: string, token: string) => fn(group, token),
        { invalidate: [["authz"]], onSuccess }),
      { wrapper });
    await act(() => result.current.mutateAsync("g1"));
    expect(fn).toHaveBeenCalledWith("g1", "tok");
    const keys = invalidate.mock.calls.map(([f]) => f?.queryKey);
    expect(keys).toEqual(expect.arrayContaining([ENTITLEMENTS_KEY, ["authz"]]));
    expect(onSuccess).toHaveBeenCalledWith(undefined, "g1");
  });

  it("refreshes nothing when the server refuses, and keeps the ApiError", async () => {
    const { invalidate, wrapper } = setup();
    const refusal = new ApiError(403, "cannot grant payroll:run: beyond your reach");
    const { result } = renderHook(() => useAccessMutation(() => Promise.reject(refusal)), { wrapper });
    act(() => result.current.mutate(undefined));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toBe(refusal);
    expect(invalidate).not.toHaveBeenCalled();
  });

  it("does not call the server when signed out", async () => {
    useAuth.setState({ token: null, userId: null, email: null });
    const { wrapper } = setup();
    const fn = vi.fn();
    const { result } = renderHook(() => useAccessMutation(fn), { wrapper });
    act(() => result.current.mutate(undefined));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(fn).not.toHaveBeenCalled();
  });
});
