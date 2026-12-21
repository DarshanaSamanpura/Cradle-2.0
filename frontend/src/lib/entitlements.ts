// What the signed-in user may do, for hiding or disabling what they cannot.
//
// DERIVED FROM docs/reference/AUTHORIZATION.md §6a. Per-user mode only.
//
// This is a courtesy, never a control: the server checks every call again,
// so hiding a button does not protect anything, and a missing hide only costs
// the user a 403 they can read. Never compute anything stricter here — in
// particular not the reach rule — since a second implementation drifts from
// the server's.

import { useMemo } from "react";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { api, isApiError } from "./api";
import { useAuth } from "../store/auth";
import type { Entitlements } from "../types/authz";

/** Invalidate this after any write that can change the caller's own access. */
export const ENTITLEMENTS_KEY = ["entitlements"] as const;

async function fetchEntitlements(token: string): Promise<Entitlements> {
  try {
    return await api.entitlements(token);
  } catch (err) {
    // A token naming no principal (issued before the framework existed) or an
    // expired one: signing in again fixes both, so drop the token and let
    // the auth guard send the user to /login.
    if (isApiError(err) && err.status === 401) useAuth.getState().clear();
    throw err;
  }
}

export function useEntitlements(): UseQueryResult<Entitlements> {
  const token = useAuth((s) => s.token);
  return useQuery({
    queryKey: [...ENTITLEMENTS_KEY, token],
    queryFn: () => fetchEntitlements(token!),
    enabled: !!token,
    // The server answered: asking again gets the same answer. Retry only a
    // request that never reached it.
    retry: (count, err) => !isApiError(err) && count < 2,
  });
}

/** Whether the caller holds `capability`. False while loading — hide first. */
export function useCan(capability: string): boolean {
  const { data } = useEntitlements();
  return data?.capabilities.includes(capability) ?? false;
}

/**
 * Every capability the caller holds, for showing information — marking the
 * capabilities an administrator does not hold in a grant picker, say — never
 * for deciding what to allow (gate with `useCan`, and let the server refuse).
 * Empty while loading. The one sanctioned way to read the list (rule F4).
 */
export function useHeldCapabilities(): ReadonlySet<string> {
  const { data } = useEntitlements();
  return useMemo(() => new Set(data?.capabilities ?? []), [data]);
}
