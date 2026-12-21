import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "../src/App";
import { useAuth } from "../src/store/auth";

const mockFetch = vi.fn();
beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
  useAuth.getState().clear();
});

afterEach(() => vi.restoreAllMocks());

function ok(body: unknown, init: ResponseInit = {}): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
}

function renderAt(initialPath = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("App", () => {
  it("shows splash while health is loading", () => {
    mockFetch.mockImplementation(() => new Promise(() => {})); // never resolves
    renderAt();
    expect(screen.getByText(/connecting/i)).toBeInTheDocument();
  });

  it("shows error splash when backend is unreachable", async () => {
    mockFetch.mockRejectedValue(new Error("network"));
    renderAt();
    // App's useQuery has retry: 1, so allow a couple of cycles before assert.
    await waitFor(
      () => expect(screen.getByText(/Backend unreachable/i)).toBeInTheDocument(),
      { timeout: 4000 }
    );
  });

  it("renders Chat directly in single mode (no auth)", async () => {
    mockFetch.mockResolvedValueOnce(
      ok({
        status: "ok",
        agent: "Acorn",
        hostname: "behaviol.misc.acorn",
        version: "0.1.0",
        languages: ["en"],
        fabric_strategy: "single",
      })
    );
    renderAt();
    await waitFor(() => screen.getByText("Acorn"));
    expect(screen.getByText(/single/)).toBeInTheDocument();
    expect(screen.getByLabelText(/message/i)).toBeInTheDocument();
  });

  it("redirects to /login in per-user mode without a token", async () => {
    mockFetch.mockResolvedValueOnce(
      ok({
        status: "ok",
        agent: "Acorn",
        hostname: "behaviol.misc.acorn",
        version: "0.1.0",
        languages: ["en"],
        fabric_strategy: "per-user",
      })
    );
    renderAt();
    // Login page has both an h1 "Sign in" and a button with the same label.
    // Disambiguate by role to avoid the multi-match error.
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: /sign in/i })).toBeInTheDocument()
    );
  });

  it("renders Chat in per-user mode when a token exists", async () => {
    useAuth.getState().setAuth({ token: "t", userId: "u1", email: "a@b" });
    perUserWithSeats({ seats: [], chosen: null });
    renderAt();
    await waitFor(() => screen.getByText(/per-user/));
    expect(screen.getByText("a@b")).toBeInTheDocument();
  });

  it("asks a person holding several seats to choose one before the page", async () => {
    useAuth.getState().setAuth({ token: "t", userId: "u1", email: "a@b" });
    perUserWithSeats({ seats: [{ id: "s1", title: "AP" }, { id: "s2", title: "Payroll" }],
                       chosen: null });
    renderAt();
    expect(await screen.findByRole("heading", { name: /choose the seat/i })).toBeInTheDocument();
    expect(screen.queryByLabelText(/message/i)).not.toBeInTheDocument();
  });
});

function perUserWithSeats(seats: { seats: { id: string; title: string }[]; chosen: string | null }) {
  mockFetch.mockImplementation((path: string) =>
    Promise.resolve(path === "/api/me/seats" ? ok(seats)
      : path === "/api/me/entitlements" ? ok({ capabilities: [], denied_columns: {} })
      : path.startsWith("/api/org/agents") ? ok({ items: [], next_cursor: null }) : ok({
      status: "ok",
      agent: "Acorn",
      hostname: "behaviol.misc.acorn",
      version: "0.1.0",
      languages: ["en"],
      fabric_strategy: "per-user",
    }))
  );
}
