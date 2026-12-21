import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { axe } from "jest-axe";
import { api, ApiError } from "../src/lib/api";
import { useCan, useEntitlements } from "../src/lib/entitlements";
import { RequireCapability } from "../src/components/RequireCapability";
import { useAuth } from "../src/store/auth";
import type { Entitlements } from "../src/types/authz";

vi.mock("../src/lib/api", async (importActual) => {
  const actual = await importActual<typeof import("../src/lib/api")>();
  return { ...actual, api: { ...actual.api, entitlements: vi.fn() } };
});

const entitlementsCall = api.entitlements as unknown as Mock;

function entitled(...capabilities: string[]): Entitlements {
  return {
    principal_id: "u1", kind: "human", acting_for: "u1", seat_id: null, tenant_id: null,
    capabilities, denied_columns: {}, row_filters: {},
  };
}

function renderWith(ui: ReactElement, path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}

function CanProbe({ capability }: { capability: string }) {
  return <p>{useCan(capability) ? "allowed" : "hidden"}</p>;
}

function EntitlementsProbe() {
  const { data, isError } = useEntitlements();
  if (isError) return <p>failed</p>;
  return <p>{data ? data.capabilities.join(",") : "loading"}</p>;
}

beforeEach(() => {
  entitlementsCall.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

describe("useCan", () => {
  it("is true for a held capability", async () => {
    entitlementsCall.mockResolvedValue(entitled("payroll:run"));
    renderWith(<CanProbe capability="payroll:run" />);
    expect(await screen.findByText("allowed")).toBeInTheDocument();
    expect(entitlementsCall).toHaveBeenCalledWith("tok");
  });

  it("is false for one not held", async () => {
    entitlementsCall.mockResolvedValue(entitled("payroll:read"));
    renderWith(<CanProbe capability="payroll:run" />);
    await waitFor(() => expect(entitlementsCall).toHaveBeenCalled());
    expect(screen.getByText("hidden")).toBeInTheDocument();
  });

  it("is false while loading, so nothing flashes into view", () => {
    entitlementsCall.mockImplementation(() => new Promise(() => {}));
    renderWith(<CanProbe capability="payroll:run" />);
    expect(screen.getByText("hidden")).toBeInTheDocument();
  });

  it("asks nothing without a token", () => {
    useAuth.setState({ token: null });
    renderWith(<CanProbe capability="payroll:run" />);
    expect(screen.getByText("hidden")).toBeInTheDocument();
    expect(entitlementsCall).not.toHaveBeenCalled();
  });
});

describe("useEntitlements", () => {
  it("drops the token on a 401, so the user signs in again", async () => {
    entitlementsCall.mockRejectedValue(new ApiError(401, "unknown principal — sign in again"));
    renderWith(<EntitlementsProbe />);
    await waitFor(() => expect(useAuth.getState().token).toBeNull());
  });

  it("keeps the token on any other failure", async () => {
    entitlementsCall.mockRejectedValue(new ApiError(500, "boom"));
    renderWith(<EntitlementsProbe />);
    expect(await screen.findByText("failed")).toBeInTheDocument();
    expect(useAuth.getState().token).toBe("tok");
  });
});

describe("RequireCapability", () => {
  function routes() {
    return (
      <Routes>
        <Route path="/" element={<p>home</p>} />
        <Route path="/login" element={<p>login</p>} />
        <Route
          path="/admin"
          element={
            <RequireCapability capability="authz_group:list">
              <p>admin</p>
            </RequireCapability>
          }
        />
      </Routes>
    );
  }

  it("renders the page for an entitled user", async () => {
    entitlementsCall.mockResolvedValue(entitled("authz_group:list"));
    renderWith(routes(), "/admin");
    expect(await screen.findByText("admin")).toBeInTheDocument();
  });

  it("redirects an unentitled user home, not to a 403 page", async () => {
    entitlementsCall.mockResolvedValue(entitled());
    renderWith(routes(), "/admin");
    expect(await screen.findByText("home")).toBeInTheDocument();
  });

  it("fails closed when entitlements cannot be read", async () => {
    entitlementsCall.mockRejectedValue(new ApiError(500, "boom"));
    renderWith(routes(), "/admin");
    expect(await screen.findByText("home")).toBeInTheDocument();
  });

  it("sends a signed-out user to sign in", () => {
    useAuth.setState({ token: null });
    renderWith(routes(), "/admin");
    expect(screen.getByText("login")).toBeInTheDocument();
  });

  it("honours a custom redirect", async () => {
    entitlementsCall.mockResolvedValue(entitled());
    renderWith(
      <Routes>
        <Route path="/elsewhere" element={<p>elsewhere</p>} />
        <Route
          path="/admin"
          element={
            <RequireCapability capability="x:y" redirectTo="/elsewhere">
              <p>admin</p>
            </RequireCapability>
          }
        />
      </Routes>,
      "/admin"
    );
    expect(await screen.findByText("elsewhere")).toBeInTheDocument();
  });

  it("shows an accessible spinner while checking", async () => {
    entitlementsCall.mockImplementation(() => new Promise(() => {}));
    const { container } = renderWith(routes(), "/admin");
    expect(screen.getByRole("status", { name: "Checking access" })).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });
});
