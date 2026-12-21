import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { isApiError } from "../src/lib/api";
import {
  createSchedule,
  deleteSchedule,
  updateSchedule,
  useCreateSchedule,
  useDeleteSchedule,
  useSchedules,
} from "../src/lib/schedules";
import { useAuth } from "../src/store/auth";
import type { Schedule } from "../src/types/org";

const mockFetch = vi.fn();

const WEEKLY: Schedule = {
  id: "sch-1",
  seat_id: "seat 1",
  instruction: "Email me how Colombo did last week",
  rrule: "FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;BYMINUTE=0",
  at: null,
  timezone: "Asia/Colombo",
  description: "every week on Monday at 08:00 (Asia/Colombo)",
  next_runs: ["2026-10-12T02:30:00+00:00"],
  next_runs_local: ["2026-10-12T08:00:00+05:30"],
  last_run_at: null,
  created_by: "u1",
};

function respond(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderWith(ui: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

afterEach(() => vi.restoreAllMocks());

function lastCall(): [string, RequestInit] {
  return mockFetch.mock.calls.at(-1) as [string, RequestInit];
}

describe("schedule requests", () => {
  it("create, change and delete address the seat's schedules", async () => {
    mockFetch.mockResolvedValueOnce(respond(WEEKLY, 201));
    await createSchedule("tok", "seat 1", { instruction: "x", rrule: "FREQ=DAILY" });
    expect(lastCall()[0]).toBe("/api/org/agents/seat%201/schedules");
    expect(lastCall()[1].method).toBe("POST");
    expect(JSON.parse(lastCall()[1].body as string)).toEqual({ instruction: "x", rrule: "FREQ=DAILY" });

    mockFetch.mockResolvedValueOnce(respond(WEEKLY));
    await updateSchedule("tok", "seat 1", "sch-1", { at: "2026-10-09T16:00" });
    expect(lastCall()[0]).toBe("/api/org/agents/seat%201/schedules/sch-1");
    expect(lastCall()[1].method).toBe("PATCH");

    mockFetch.mockResolvedValueOnce(respond(null, 204));
    await deleteSchedule("tok", "seat 1", "sch-1");
    expect(lastCall()[1].method).toBe("DELETE");
    expect(new Headers(lastCall()[1].headers).get("Authorization")).toBe("Bearer tok");
  });

  it("a refusal arrives as an ApiError carrying the server's reason", async () => {
    mockFetch.mockResolvedValueOnce(
      respond({ detail: "it would run more often than every 15 minutes" }, 422));
    const err = await createSchedule("tok", "s", { instruction: "x", rrule: "FREQ=MINUTELY" })
      .catch((e: unknown) => e);
    expect(isApiError(err) && err.status === 422 && err.detail).toContain("every 15 minutes");
  });
});

function Schedules({ seatId }: { seatId: string }): ReactElement {
  const { items } = useSchedules(seatId);
  const create = useCreateSchedule(seatId);
  const remove = useDeleteSchedule(seatId);
  return (
    <div>
      <ul>
        {items.map((s) => (
          <li key={s.id}>
            {s.description} — next {s.next_runs[0]}
            <button onClick={() => remove.mutate(s.id)}>Delete</button>
          </li>
        ))}
      </ul>
      <button onClick={() => create.mutate({ instruction: "x", rrule: "FREQ=DAILY;BYHOUR=9" })}>
        Add
      </button>
    </div>
  );
}

describe("useSchedules and the mutations", () => {
  it("lists, and refetches after a change", async () => {
    mockFetch.mockResolvedValueOnce(respond({ items: [WEEKLY], next_cursor: null }));
    renderWith(<Schedules seatId="seat-1" />);
    expect(await screen.findByText(/every week on Monday at 08:00/)).toBeInTheDocument();

    mockFetch.mockResolvedValueOnce(respond(null, 204)).mockResolvedValueOnce(respond({ items: [], next_cursor: null }));
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByText(/every week/)).not.toBeInTheDocument());
    expect(mockFetch.mock.calls.map((c) => (c[1] as RequestInit).method ?? "GET"))
      .toEqual(["GET", "DELETE", "GET"]);
  });

  it("does not ask before there is a seat or a token", () => {
    useAuth.setState({ token: null, userId: null, email: null });
    renderWith(<Schedules seatId="seat-1" />);
    expect(mockFetch).not.toHaveBeenCalled();
  });
});
