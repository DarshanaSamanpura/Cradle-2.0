// Setting up and changing an agent seat by conversation.
//
// DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Setting up by
// conversation") and docs/guides/FRONTEND-CONFORMANCE.md (rule F9).
//
// The setup assistant only proposes; the person confirms each proposal on a
// card, and the confirmed ones are applied here through the seat's ordinary
// endpoints, as the person — never by the assistant, never by a screen's own
// code. When no assistant is installed, `useSetupAssistant` says so and the
// screen offers the seat page instead.

import { useMutation, useQuery, type UseMutationResult, type UseQueryResult } from "@tanstack/react-query";
import { apiRequest } from "./api";
import { useAccessMutation } from "./access";
import { useAuth } from "../store/auth";
import type { SetupAssistantStatus, SetupProposal, SetupReply, SetupTurn } from "../types/org";

/** Screens key their org queries under this root, so one refresh covers them. */
export const ORG_KEY = ["org"] as const;

export function useSetupAssistant(): UseQueryResult<SetupAssistantStatus> {
  const token = useAuth((s) => s.token);
  return useQuery({
    queryKey: [...ORG_KEY, "setup-assistant", token],
    queryFn: () => apiRequest<SetupAssistantStatus>("/api/org/setup-assistant", {}, token),
    enabled: !!token,
    staleTime: Infinity,
  });
}

/** A turn with the proposals the person accepted but has not applied yet: the
 * assistant is told, and a repeat of one is never offered again
 * (CRADLE-DECISIONS.md #70). Send the proposals exactly as they came back. */
export interface ConverseInput {
  turns: SetupTurn[];
  pending?: SetupProposal[];
}

/** One turn: send the whole conversation so far, get the reply. Changes nothing.
 * Pass `{ turns, pending }` once the person has accepted a card. */
export function useConverse(seatId: string): UseMutationResult<SetupReply, Error, SetupTurn[] | ConverseInput> {
  const token = useAuth((s) => s.token);
  return useMutation({
    mutationFn: (input: SetupTurn[] | ConverseInput) => {
      const { turns, pending = [] } = Array.isArray(input) ? { turns: input } : input;
      const body = pending.length ? { turns, pending } : { turns };
      return token
        ? apiRequest<SetupReply>(`/api/org/agents/${encodeURIComponent(seatId)}/conversation`,
          { method: "POST", body: JSON.stringify(body) }, token)
        : Promise.reject(new Error("signed out"));
    },
  });
}

export interface ApplyResult {
  applied: SetupProposal[];
  /** The proposal the server refused, and why; the ones after it were not tried. */
  failed: { proposal: SetupProposal; error: unknown } | null;
}

// Delegate before anything that needs the capability (a limit, a subscription
// the seat can only hear once it may read); stop listening before taking a
// capability away.
// Memory instructions follow the job they were drafted from.
const ORDER: Record<SetupProposal["kind"], number> = {
  describe: 0, memory: 1, delegate: 2, limit: 3, ask_first: 4, unsubscribe: 5, subscribe: 6, budget: 7,
  deadline: 8, revoke: 9,
};

/** Applies confirmed proposals in a safe order, stopping at the first refusal. */
export async function applyProposals(seatId: string, proposals: SetupProposal[],
  token: string): Promise<ApplyResult> {
  const applied: SetupProposal[] = [];
  const sorted = [...proposals].sort((a, b) => ORDER[a.kind] - ORDER[b.kind]);
  for (const proposal of sorted) {
    try {
      await apply(`/api/org/agents/${encodeURIComponent(seatId)}`, proposal, token);
      applied.push(proposal);
    } catch (error) {
      return { applied, failed: { proposal, error } };
    }
  }
  return { applied, failed: null };
}

async function apply(seat: string, p: SetupProposal, token: string): Promise<void> {
  const send = (path: string, method: string, body?: unknown): Promise<unknown> =>
    apiRequest(`${seat}${path}`, { method, body: body === undefined ? undefined : JSON.stringify(body) }, token);
  const cap = (key: string): string => `/delegations/${encodeURIComponent(key)}`;
  switch (p.kind) {
    case "delegate":
      for (const key of p.capabilities) await send(cap(key), "PUT");
      return;
    case "revoke":
      for (const key of p.capabilities) await send(cap(key), "DELETE");
      return;
    case "limit":
      await (p.condition === null
        ? send(`${cap(p.capability)}/condition`, "DELETE")
        : send(`${cap(p.capability)}/condition`, "PUT", { condition: p.condition, description: p.description }));
      return;
    case "ask_first":
      await send(`${cap(p.capability)}/preauthorized`, "PUT", { preauthorized: !p.ask });
      return;
    case "subscribe":
      await send("/subscriptions", "POST", {
        event_key: p.event_key, filter: p.filter, filter_description: p.filter_description,
        pile: p.pile, stuck_after_hours: p.stuck_after_hours,
      });
      return;
    case "unsubscribe":
      await send(`/subscriptions/${encodeURIComponent(p.event_key)}`, "DELETE");
      return;
    case "budget":
      await send(`/budgets/${encodeURIComponent(p.metric)}/${p.period}`, "PUT", { cap: p.cap, warn_at: p.warn_at });
      return;
    case "deadline":
      await send("/deadline", "PUT", { hours: p.hours });
      return;
    case "describe":
      await send("/description", "PUT", { description: p.description });
      return;
    case "memory":
      await send("/memory", "PUT", {
        remember: p.remember, never_remember: p.never_remember, link_to: p.link_to, look_first: p.look_first,
      });
      return;
  }
}

/**
 * Applies the person's confirmed proposals. Delegations change access, so this
 * is an access write: entitlements and org queries refresh even when a later
 * proposal was refused — the earlier ones did apply.
 */
export function useApplyProposals(seatId: string): UseMutationResult<ApplyResult, Error, SetupProposal[]> {
  return useAccessMutation(
    (proposals: SetupProposal[], token: string) => applyProposals(seatId, proposals, token),
    { invalidate: [ORG_KEY] },
  );
}
