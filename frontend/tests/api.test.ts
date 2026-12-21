import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, apiRequest, ApiError, isApiError } from "../src/lib/api";

const mockFetch = vi.fn();

beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

function ok(body: unknown, init: ResponseInit = { status: 200 }): Response {
  return new Response(JSON.stringify(body), {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
}

describe("api.health", () => {
  it("returns health payload", async () => {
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
    const h = await api.health();
    expect(h.agent).toBe("Acorn");
    expect(h.fabric_strategy).toBe("single");
  });
});

describe("api.register / login", () => {
  it("posts JSON and returns token", async () => {
    mockFetch.mockResolvedValueOnce(
      ok({ user_id: "u1", email: "a@b.com", token: "x.y.z" })
    );
    const r = await api.register("a@b.com", "secret");
    expect(r.token).toBe("x.y.z");

    const [, init] = mockFetch.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(init.headers.get("Content-Type")).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ email: "a@b.com", password: "secret" });
  });

  it("login bubbles backend error message", async () => {
    mockFetch.mockResolvedValueOnce(
      ok({ detail: "invalid credentials" }, { status: 401 })
    );
    await expect(api.login("bob", "wrong")).rejects.toThrow(/invalid credentials/);
  });

  it("non-JSON error body falls back to text", async () => {
    mockFetch.mockResolvedValueOnce(
      new Response("internal error", { status: 500 })
    );
    await expect(api.login("a", "b")).rejects.toThrow(/internal error/);
  });
});

describe("api.me", () => {
  it("attaches Authorization header when token provided", async () => {
    mockFetch.mockResolvedValueOnce(
      ok({ agent: "Acorn", fabric: "user_u1", user_id: "u1", email: "a@b.com" })
    );
    await api.me("tok");
    const [, init] = mockFetch.mock.calls[0];
    expect(init.headers.get("Authorization")).toBe("Bearer tok");
  });

  it("omits Authorization when no token", async () => {
    mockFetch.mockResolvedValueOnce(ok({ agent: "Acorn", fabric: "shared" }));
    await api.me();
    const [, init] = mockFetch.mock.calls[0];
    expect(init.headers.get("Authorization")).toBeNull();
  });
});

describe("ApiError", () => {
  async function failure(response: Response): Promise<ApiError> {
    mockFetch.mockResolvedValueOnce(response);
    const err = await api.entitlements("tok").catch((e: unknown) => e);
    if (!isApiError(err)) throw new Error("expected an ApiError");
    return err;
  }

  it("keeps the status and the server's reason verbatim", async () => {
    const reason = "cannot grant payroll:run: the group would be beyond your reach";
    const err = await failure(ok({ detail: reason }, { status: 403 }));
    expect(err.status).toBe(403);
    expect(err.detail).toBe(reason);
    expect(err.capability).toBeUndefined();
    expect(err.message).toBe(`403 ${reason}`);
  });

  it("carries the capability of a plain 'not permitted'", async () => {
    const err = await failure(
      ok({ detail: "not permitted", capability: "authz_group:list" }, { status: 403 })
    );
    expect(err.capability).toBe("authz_group:list");
  });

  it("carries a machine-readable code, and none when the server sends none", async () => {
    const seat = await failure(ok({ detail: "you hold several seats — choose one to act in",
                                    code: "seat_required" }, { status: 409 }));
    expect([seat.status, seat.code]).toEqual([409, "seat_required"]);
    const conflict = await failure(ok({ detail: "a group named x exists" }, { status: 409 }));
    expect(conflict.code).toBeUndefined();
  });

  it("turns FastAPI's validation list into a sentence", async () => {
    const detail = [
      { loc: ["body", "name"], msg: "String should have at least 1 character", type: "x" },
      { loc: ["body", "scope"], msg: "Input should be 'group' or 'principal'", type: "y" },
    ];
    const err = await failure(ok({ detail }, { status: 422 }));
    expect(err.detail).toBe(
      "name: String should have at least 1 character; scope: Input should be 'group' or 'principal'"
    );
  });

  it("stringifies any other non-string detail rather than guessing", async () => {
    const detail = [{ unexpected: true }];
    const err = await failure(ok({ detail }, { status: 422 }));
    expect(err.detail).toBe(JSON.stringify(detail));
  });

  it("stringifies a JSON body with no detail at all", async () => {
    const err = await failure(ok({ oops: true }, { status: 500 }));
    expect(err.detail).toBe('{"oops":true}');
  });

  it("falls back to the text body", async () => {
    const err = await failure(new Response("bad gateway", { status: 502 }));
    expect(err.detail).toBe("bad gateway");
  });

  it("is not confused with an ordinary error", () => {
    expect(isApiError(new Error("x"))).toBe(false);
    expect(isApiError(new ApiError(404, "not found"))).toBe(true);
  });
});

describe("api.entitlements", () => {
  it("sends the token", async () => {
    mockFetch.mockResolvedValueOnce(ok({ capabilities: [] }));
    await api.entitlements("tok");
    const [path, init] = mockFetch.mock.calls[0];
    expect(path).toBe("/api/me/entitlements");
    expect(init.headers.get("Authorization")).toBe("Bearer tok");
  });
});

describe("api seats", () => {
  it("reads the seats held and chooses one with the caller's token", async () => {
    mockFetch.mockResolvedValueOnce(ok({ seats: [{ id: "s1", title: "AP" }], chosen: null }));
    expect((await api.mySeats("tok")).seats[0].title).toBe("AP");
    const [path, init] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(path).toBe("/api/me/seats");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer tok");

    mockFetch.mockResolvedValueOnce(ok({ seat_id: "s1", token: "tok2" }));
    expect((await api.chooseSeat("tok", "s1")).token).toBe("tok2");
    const [choosePath, chooseInit] = mockFetch.mock.calls[1] as [string, RequestInit];
    expect([choosePath, chooseInit.method, chooseInit.body]).toEqual(
      ["/api/me/seat", "POST", JSON.stringify({ seat_id: "s1" })]);
  });
});

describe("apiRequest", () => {
  it("is the shared request: token, JSON body, 204 and failures as ApiError", async () => {
    mockFetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(apiRequest("/api/org/agents/s1/delegations/x", { method: "PUT" }, "tok")).resolves.toBeUndefined();
    const [, init] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer tok");

    mockFetch.mockResolvedValueOnce(ok({ id: "g1" }, { status: 201 }));
    expect(await apiRequest<{ id: string }>("/api/admin/groups", { method: "POST", body: "{}" }, "tok")).toEqual({ id: "g1" });
    const [, post] = mockFetch.mock.calls[1] as [string, RequestInit];
    expect(new Headers(post.headers).get("Content-Type")).toBe("application/json");

    mockFetch.mockResolvedValueOnce(ok({ detail: "a group named g already exists" }, { status: 409 }));
    const err = await apiRequest("/api/admin/groups", { method: "POST", body: "{}" }, "tok").catch((e: unknown) => e);
    expect(isApiError(err) && [err.status, err.detail]).toEqual([409, "a group named g already exists"]);
  });
});
