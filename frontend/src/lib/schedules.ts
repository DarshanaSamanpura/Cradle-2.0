// An agent seat's schedules — work it does at a time or on a recurrence.
//
// DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §12 and CRADLE-DECISIONS.md #55, #56.
// Per-user mode only.
//
// A person manages the schedules of the agent seats they manage; the agent
// manages its own in chat. Each schedule carries its next runs in its time zone —
// show those, not only the rule: they are what will actually happen. The server
// checks every call (own seat, limits, the shortest interval); refusals arrive as
// `ApiError`s for `<Refusal>`.

import { useMutation, useQueryClient, type UseMutationResult } from "@tanstack/react-query";
import { apiRequest } from "./api";
import { pagePath, usePagedList, type Page, type PagedList } from "./paging";
import { useAuth } from "../store/auth";
import type { Schedule, ScheduleChanges, ScheduleInput } from "../types/org";

export const SCHEDULES_KEY = ["schedules"] as const;

function path(seatId: string, scheduleId?: string): string {
  const base = `/api/org/agents/${encodeURIComponent(seatId)}/schedules`;
  return scheduleId === undefined ? base : `${base}/${encodeURIComponent(scheduleId)}`;
}

/** One page of the seat's schedules, soonest first. */
export function listSchedules(token: string, seatId: string,
                              cursor?: string | null): Promise<Page<Schedule>> {
  return apiRequest<Page<Schedule>>(pagePath(path(seatId), {}, cursor), {}, token);
}

export function createSchedule(token: string, seatId: string,
                               input: ScheduleInput): Promise<Schedule> {
  return apiRequest<Schedule>(path(seatId), { method: "POST", body: JSON.stringify(input) },
                              token);
}

export function updateSchedule(token: string, seatId: string, scheduleId: string,
                               changes: ScheduleChanges): Promise<Schedule> {
  return apiRequest<Schedule>(path(seatId, scheduleId),
                              { method: "PATCH", body: JSON.stringify(changes) }, token);
}

export function deleteSchedule(token: string, seatId: string, scheduleId: string): Promise<void> {
  return apiRequest<void>(path(seatId, scheduleId), { method: "DELETE" }, token);
}

/** The seat's live schedules, soonest first, a page at a time. */
export function useSchedules(seatId: string | null): PagedList<Schedule> {
  return usePagedList<Schedule>([...SCHEDULES_KEY, seatId], path(seatId ?? ""), {},
                                { enabled: !!seatId });
}

function useScheduleMutation<TVars, TResult>(
  seatId: string,
  fn: (token: string, vars: TVars) => Promise<TResult>,
): UseMutationResult<TResult, Error, TVars> {
  const token = useAuth((s) => s.token);
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (vars: TVars) => (token ? fn(token, vars) : Promise.reject(new Error("signed out"))),
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: [...SCHEDULES_KEY, seatId] });
    },
  });
}

export function useCreateSchedule(seatId: string): UseMutationResult<Schedule, Error, ScheduleInput> {
  return useScheduleMutation(seatId, (token, input: ScheduleInput) =>
    createSchedule(token, seatId, input));
}

export function useUpdateSchedule(
  seatId: string,
): UseMutationResult<Schedule, Error, { scheduleId: string; changes: ScheduleChanges }> {
  return useScheduleMutation(seatId, (token, v: { scheduleId: string; changes: ScheduleChanges }) =>
    updateSchedule(token, seatId, v.scheduleId, v.changes));
}

export function useDeleteSchedule(seatId: string): UseMutationResult<void, Error, string> {
  return useScheduleMutation(seatId, (token, scheduleId: string) =>
    deleteSchedule(token, seatId, scheduleId));
}
