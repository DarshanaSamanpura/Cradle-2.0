// Writes that can change who may do what.
//
// DERIVED FROM docs/reference/AUTHORIZATION.md §6a and
// docs/guides/FRONTEND-CONFORMANCE.md (rule F6).
//
// Granting a capability, adding a member, setting a restriction, appointing a
// holder, delegating to an agent seat: any of these can change the caller's own
// access (an administrator editing a group they belong to; a manager changing
// the seat they act in), so entitlements are refetched after every one, on top
// of whatever the screen itself shows. Use this instead of `useMutation` for
// them, and the refresh cannot be forgotten.

import {
  useMutation,
  useQueryClient,
  type QueryKey,
  type UseMutationResult,
} from "@tanstack/react-query";
import { ENTITLEMENTS_KEY } from "./entitlements";
import { useAuth } from "../store/auth";

export interface AccessMutationOptions<TData, TVars> {
  /** The screen's own query keys to refresh too, e.g. `[["authz"]]`. */
  invalidate?: readonly QueryKey[];
  onSuccess?: (data: TData, vars: TVars) => void;
}

/**
 * A mutation whose `fn` receives the caller's token, and which refreshes
 * `ENTITLEMENTS_KEY` and `invalidate` when it succeeds. Its `error` is an
 * `ApiError` for `<Refusal>` when `fn` uses `apiRequest`.
 */
export function useAccessMutation<TData, TVars>(
  fn: (vars: TVars, token: string) => Promise<TData>,
  options: AccessMutationOptions<TData, TVars> = {},
): UseMutationResult<TData, Error, TVars> {
  const token = useAuth((s) => s.token);
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (vars: TVars) => {
      if (!token) return Promise.reject(new Error("signed out"));
      return fn(vars, token);
    },
    onSuccess: async (data, vars) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ENTITLEMENTS_KEY }),
        ...(options.invalidate ?? []).map((queryKey) => queryClient.invalidateQueries({ queryKey })),
      ]);
      options.onSuccess?.(data, vars);
    },
  });
}
