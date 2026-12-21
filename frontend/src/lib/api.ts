// Backend HTTP client. Uses relative paths so dev (Vite proxy) and prod
// (single host) share the same code.
//
// DERIVED FROM AGENT.md §8 (Interfaces).

import type { Entitlements } from "../types/authz";
import type { MySeats, SeatChoice } from "../types/org";

export interface Health {
  status: "ok";
  agent: string;
  hostname: string;
  version: string;
  languages: string[];
  fabric_strategy: "single" | "per-user";
}

export interface AuthResponse {
  user_id: string;
  email: string;
  token: string;
}

export interface MeResponse {
  agent: string;
  fabric: string;
  fabric_strategy?: "single" | "per-user";
  user_id?: string;
  email?: string;
}

/**
 * A non-2xx response. `detail` is the server's own reason — for an
 * authorization refusal (403), a duplicate (409) or an invalid restriction
 * (422) it is written for a human and should be shown verbatim, never
 * rephrased. `capability` is set on a plain "not permitted" 403. `code` is
 * set where the client must act on the kind of refusal rather than show it —
 * today only `"seat_required"` (see `lib/seats.ts`).
 */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly capability?: string;
  readonly code?: string;

  constructor(status: number, detail: string, capability?: string, code?: string) {
    super(`${status} ${detail}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.capability = capability;
    this.code = code;
  }
}

export function isApiError(err: unknown): err is ApiError {
  return err instanceof ApiError;
}

/**
 * FastAPI's own request validation (a 422 before any service runs) sends a list
 * of `{loc, msg}` rather than a sentence; turn it into one, e.g.
 * "name: String should have at least 1 character".
 */
function validationText(detail: unknown): string | undefined {
  if (!Array.isArray(detail) || detail.length === 0) return undefined;
  const parts: string[] = [];
  for (const item of detail) {
    if (!item || typeof item !== "object") return undefined;
    const { loc, msg } = item as Record<string, unknown>;
    if (typeof msg !== "string") return undefined;
    // loc starts with where the value came from ("body", "query", "path").
    const field = Array.isArray(loc) ? loc.slice(1).join(".") : "";
    parts.push(field ? `${field}: ${msg}` : msg);
  }
  return parts.join("; ");
}

/** The `ApiError` for a non-2xx answer — also used by `lib/agui.ts` before a stream. */
export async function toApiError(res: Response): Promise<ApiError> {
  // Clone first — if .json() consumes the body and parsing fails, the
  // fallback to .text() would otherwise trip "Body is unusable".
  try {
    const body: unknown = await res.clone().json();
    if (body && typeof body === "object") {
      const { detail, capability, code } = body as Record<string, unknown>;
      const text = typeof detail === "string" ? detail
        : validationText(detail) ?? JSON.stringify(detail ?? body);
      return new ApiError(res.status, text,
        typeof capability === "string" ? capability : undefined,
        typeof code === "string" ? code : undefined);
    }
  } catch {
    // not JSON — fall through to the text body
  }
  return new ApiError(res.status, await res.text());
}

/**
 * The one way to call the backend: sends the token, and turns every non-2xx
 * answer into an `ApiError` carrying the server's `detail` and `code`. Page
 * `api.ts` files call this; raw `fetch` to `/api` outside `lib/` fails
 * `make audit` (rule F1, docs/guides/FRONTEND-CONFORMANCE.md).
 */
export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(path, { ...init, headers });
  if (!res.ok) throw await toApiError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  /** What the caller may do — per-user mode only. Needs no capability. */
  entitlements: (token: string) => apiRequest<Entitlements>("/api/me/entitlements", {}, token),
  health: () => apiRequest<Health>("/api/health"),
  me: (token?: string | null) => apiRequest<MeResponse>("/api/me", {}, token),
  /** The seats the caller holds and the one chosen. Per-user mode; needs no capability. */
  mySeats: (token: string) => apiRequest<MySeats>("/api/me/seats", {}, token),
  /** Act in `seatId` from now on: the answer carries a new token naming it. */
  chooseSeat: (token: string, seatId: string) =>
    apiRequest<SeatChoice>("/api/me/seat", {
      method: "POST",
      body: JSON.stringify({ seat_id: seatId }),
    }, token),
  register: (email: string, password: string) =>
    apiRequest<AuthResponse>("/api/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  login: (email: string, password: string) =>
    apiRequest<AuthResponse>("/api/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
};
