// The seat the signed-in person acts in.
//
// DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §2 and AUTHORIZATION.md §6a.
// Per-user mode only.
//
// A person holding several positions acts in one at a time. Until they choose,
// every request is refused with a 409 whose `code` is "seat_required". The
// choice travels in the token: choosing re-issues it, which changes every
// token-keyed query, entitlements included — what the person may do is the
// seat's, not their own. The server reads holdership on every request, so the
// token only selects among the seats held now; nothing here is a control.

import { useEffect } from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";
import { api, isApiError } from "./api";
import { useEntitlements } from "./entitlements";
import { useAuth } from "../store/auth";
import type { MySeats, SeatChoice } from "../types/org";

export const SEATS_KEY = ["seats"] as const;

/** The 409 that means "choose a seat first" — not a conflict to show. */
export function isSeatRequired(err: unknown): boolean {
  return isApiError(err) && err.status === 409 && err.code === "seat_required";
}

/** Whether `seats` leaves the person needing to choose before acting. */
export function needsChoice(seats: MySeats): boolean {
  return seats.seats.length > 1 && seats.chosen === null;
}

export function useSeats(): UseQueryResult<MySeats> {
  const token = useAuth((s) => s.token);
  return useQuery({
    queryKey: [...SEATS_KEY, token],
    queryFn: () => api.mySeats(token!),
    enabled: !!token,
    retry: (count, err) => !isApiError(err) && count < 2,
  });
}

/** Act in another seat. Everything shown may change with it, so every query refetches. */
export function useChooseSeat(): UseMutationResult<SeatChoice, Error, string> {
  const token = useAuth((s) => s.token);
  const setToken = useAuth((s) => s.setToken);
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (seatId: string) => api.chooseSeat(token!, seatId),
    onSuccess: async (choice) => {
      setToken(choice.token);
      await queryClient.invalidateQueries();
    },
  });
}

/**
 * Re-reads the seats when any request comes back "seat_required" — a person
 * appointed to a second position mid-session starts getting those, and the
 * gate should then offer the choice instead of each page showing a 409.
 */
export function useRefetchSeatsOnSeatRequired(): void {
  const queryClient = useQueryClient();
  useEffect(() => {
    const refetch = (err: unknown): void => {
      if (isSeatRequired(err)) void queryClient.invalidateQueries({ queryKey: SEATS_KEY });
    };
    const offQueries = queryClient.getQueryCache().subscribe((event) => {
      if (event.type === "updated" && event.action.type === "error") refetch(event.action.error);
    });
    const offMutations = queryClient.getMutationCache().subscribe((event) => {
      if (event.type === "updated" && event.action.type === "error") refetch(event.action.error);
    });
    return () => {
      offQueries();
      offMutations();
    };
  }, [queryClient]);
}

/**
 * The seat the caller acts in now, or null — from entitlements, so it is set
 * for a person holding one seat too (where `useSeats().chosen` stays null). An
 * inbox item whose `addressed_to_id` differs is one they cover for a vacant seat.
 */
export function useActingSeatId(): string | null {
  return useEntitlements().data?.seat_id ?? null;
}
