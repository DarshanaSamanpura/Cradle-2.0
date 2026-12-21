// The inbox: what agents could not settle alone, and the person's decisions.
//
// DERIVED FROM docs/reference/INBOX.md and docs/guides/FRONTEND-CONFORMANCE.md
// (rule F8). Per-user mode only.
//
// An approval binds to the proposal version the person saw: if the agent has
// revised it since, the server refuses with 409 and runs nothing. These hooks
// make that impossible to forget — `approve` and `correct` do not type-check
// without a version, and a message always says which version it was written
// against. Screens send inbox decisions and messages only through here.

import { useEffect, useState } from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";
import { apiRequest } from "./api";
import { usePagedList, type PagedList } from "./paging";
import { useAuth } from "../store/auth";
import type { DecisionResult, Item, ItemSummary, MessageResult, Proposal } from "../types/inbox";

export const INBOX_KEY = ["inbox"] as const;
/** Approving runs the agent's call, which changes the records a case view shows. */
const PROCESS_KEY = ["process"] as const;

/** Polled: there is no push for the inbox yet. */
const POLL_MS = 30_000;

/** Most urgent first, a page at a time; `total` counts every item in `state`. */
export function useInbox(state: "open" | "all" = "open"): PagedList<ItemSummary> {
  return usePagedList<ItemSummary>([...INBOX_KEY, "list", state], "/api/inbox", { state },
                                   { refetchInterval: POLL_MS });
}

export function useInboxItem(itemId: string): UseQueryResult<Item> {
  const token = useAuth((s) => s.token);
  return useQuery({
    queryKey: [...INBOX_KEY, "item", itemId, token],
    queryFn: () => apiRequest<Item>(`/api/inbox/${encodeURIComponent(itemId)}`, {}, token),
    enabled: !!token,
    refetchInterval: POLL_MS,
  });
}

/** `version` is the proposal version on the person's screen — never "the latest". */
export type DecideVars =
  | { decision: "approve"; version: number; note?: string }
  | { decision: "correct"; version: number; arguments: Record<string, unknown>; note?: string }
  | { decision: "reject" | "take_over"; note?: string };

export function useDecideItem(itemId: string): UseMutationResult<DecisionResult, Error, DecideVars> {
  return useInboxWrite((vars: DecideVars, token) =>
    apiRequest<DecisionResult>(`/api/inbox/${encodeURIComponent(itemId)}/decision`,
      { method: "POST", body: JSON.stringify(vars) }, token));
}

/** `versionSeen` is the version on screen as the person wrote, or null when there is no proposal. */
export interface MessageVars {
  body: string;
  versionSeen: number | null;
}

export function useSendMessage(itemId: string): UseMutationResult<MessageResult, Error, MessageVars> {
  return useInboxWrite(({ body, versionSeen }: MessageVars, token) =>
    apiRequest<MessageResult>(`/api/inbox/${encodeURIComponent(itemId)}/messages`,
      { method: "POST", body: JSON.stringify({ body, version_seen: versionSeen }) }, token));
}

function useInboxWrite<TData, TVars>(
  fn: (vars: TVars, token: string) => Promise<TData>,
): UseMutationResult<TData, Error, TVars> {
  const token = useAuth((s) => s.token);
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (vars: TVars) => (token ? fn(vars, token) : Promise.reject(new Error("signed out"))),
    onSettled: async () => {
      // Settled, not succeeded: a 409 means the item moved on, so the screen
      // must show what is there now.
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: INBOX_KEY }),
        queryClient.invalidateQueries({ queryKey: PROCESS_KEY }),
      ]);
    },
  });
}

export interface PinnedProposal {
  /** The version the person is reading — the one to approve or correct. */
  shown: Proposal | null;
  /** The newest version on the server. */
  latest: Proposal | null;
  /** The agent revised the proposal since the person opened the item. */
  revised: boolean;
  /** Move the screen to the newest version, after the person asks to. */
  showLatest: () => void;
}

/**
 * Keeps the item on the version the person first saw, while `useInboxItem`
 * polls underneath. A revision never replaces what is on screen by itself:
 * `revised` says one arrived, and `showLatest` moves to it when the person
 * chooses. Pass `shown.version` to `useDecideItem` (rule 3 in
 * docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md).
 */
export function usePinnedProposal(item: Item | undefined): PinnedProposal {
  const [pin, setPin] = useState<{ itemId: string; version: number } | null>(null);
  const proposals = item?.proposals ?? [];
  const latest = proposals.length ? proposals[proposals.length - 1] : null;
  const pinned = pin && item && pin.itemId === item.id ? pin.version : null;

  useEffect(() => {
    if (item && latest && pinned === null) setPin({ itemId: item.id, version: latest.version });
  }, [item, latest, pinned]);

  const shown = proposals.find((p) => p.version === pinned) ?? latest;
  return {
    shown,
    latest,
    revised: !!shown && !!latest && shown.version !== latest.version,
    showLatest: () => {
      if (item && latest) setPin({ itemId: item.id, version: latest.version });
    },
  };
}
