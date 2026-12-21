import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";
import { render, renderHook, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { axe } from "jest-axe";
import { api } from "../src/lib/api";
import { useHeldCapabilities } from "../src/lib/entitlements";
import { useActingSeatId } from "../src/lib/seats";
import { AgentIcon } from "../src/components/AgentIcon";
import { useAuth } from "../src/store/auth";

vi.mock("../src/lib/api", async (importActual) => {
  const actual = await importActual<typeof import("../src/lib/api")>();
  return { ...actual, api: { ...actual.api, entitlements: vi.fn() } };
});
const entitlements = api.entitlements as unknown as Mock;
const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider>
);

beforeEach(() => {
  entitlements.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

describe("useHeldCapabilities and useActingSeatId", () => {
  it("give the held capabilities as a set, and the seat acted in", async () => {
    entitlements.mockResolvedValue({ principal_id: "u1", kind: "human", acting_for: "s1", seat_id: "s1",
      tenant_id: null, capabilities: ["authz_grant:add", "matter:read"], denied_columns: {}, row_filters: {} });
    const held = renderHook(() => useHeldCapabilities(), { wrapper });
    expect(held.result.current.size).toBe(0);  // empty while loading
    await waitFor(() => expect(held.result.current.has("matter:read")).toBe(true));
    expect(held.result.current.has("trust_transfer:execute")).toBe(false);
    const seat = renderHook(() => useActingSeatId(), { wrapper });
    await waitFor(() => expect(seat.result.current).toBe("s1"));
  });
});

describe("AgentIcon", () => {
  it("is decorative beside a name, and named when it stands alone", async () => {
    const { container } = render(<p><AgentIcon /> AP Matching <AgentIcon label="agent" /></p>);
    expect(screen.getByRole("img", { name: "agent" })).toBeInTheDocument();
    expect(container.querySelectorAll("svg[aria-hidden='true']")).toHaveLength(1);
    expect(await axe(container)).toHaveNoViolations();
  });
});
