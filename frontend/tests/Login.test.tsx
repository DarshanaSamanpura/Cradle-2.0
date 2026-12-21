import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import Login from "../src/pages/Login";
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

function renderLogin() {
  return render(
    <MemoryRouter initialEntries={["/login"]}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/" element={<div>HOME</div>} />
      </Routes>
    </MemoryRouter>
  );
}

describe("Login", () => {
  it("submits credentials and stores the token on success", async () => {
    mockFetch.mockResolvedValueOnce(
      ok({ user_id: "u1", email: "a@b.com", token: "tok" })
    );
    renderLogin();
    await userEvent.type(screen.getByLabelText(/email/i), "a@b.com");
    await userEvent.type(screen.getByLabelText(/password/i), "secret");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await screen.findByText("HOME"); // navigated to /
    expect(useAuth.getState().token).toBe("tok");
  });

  it("shows the error message on failed login", async () => {
    mockFetch.mockResolvedValueOnce(
      ok({ detail: "invalid credentials" }, { status: 401 })
    );
    renderLogin();
    await userEvent.type(screen.getByLabelText(/email/i), "x@y.com");
    await userEvent.type(screen.getByLabelText(/password/i), "wrong");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid credentials/i);
  });

  it("disables the submit button while empty", () => {
    renderLogin();
    expect(screen.getByRole("button", { name: /sign in/i })).toBeDisabled();
  });
});
