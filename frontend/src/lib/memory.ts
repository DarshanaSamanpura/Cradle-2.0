// An agent seat's memory instructions — what it keeps in memory, and how.
//
// DERIVED FROM CRADLE-DECISIONS.md #106. Per-user mode only.
//
// Four parts under fixed headings, set by the seat's manager. Suggest asks the
// setup assistant for a draft and saves nothing: the person edits the draft and
// saves it with `useSetMemory`, as themselves. With no assistant installed,
// Suggest is refused with `code: "assistant_not_installed"` and the person writes
// them by hand. Refusals arrive as `ApiError`s for `<Refusal>`.

import { useMutation, useQueryClient, type UseMutationResult } from "@tanstack/react-query";
import { apiRequest } from "./api";
import { ORG_KEY } from "./setup";
import { useAuth } from "../store/auth";
import type { MemoryChange, MemoryDraftReply, MemoryInstructions } from "../types/org";

/** The four parts in order, each with the heading the agent reads it under. */
export const MEMORY_PARTS: readonly { key: keyof MemoryInstructions; heading: string }[] = [
  { key: "remember", heading: "Remember" },
  { key: "never_remember", heading: "Never remember" },
  { key: "link_to", heading: "Link it to" },
  { key: "look_first", heading: "Look first" },
];

/** The most each part may hold; the server refuses more. */
export const MEMORY_PART_MAX = 2000;

export const EMPTY_MEMORY: MemoryInstructions = { remember: "", never_remember: "", link_to: "", look_first: "" };

function path(seatId: string, draft = false): string {
  return `/api/org/agents/${encodeURIComponent(seatId)}/memory${draft ? "/draft" : ""}`;
}

/** Saves all four parts; all empty clears them. */
export function setMemory(token: string, seatId: string, memory: MemoryInstructions): Promise<MemoryChange> {
  return apiRequest<MemoryChange>(path(seatId), { method: "PUT", body: JSON.stringify(memory) }, token);
}

/** Asks the setup assistant for a draft. Saves nothing. */
export function draftMemory(token: string, seatId: string): Promise<MemoryDraftReply> {
  return apiRequest<MemoryDraftReply>(path(seatId, true), { method: "POST" }, token);
}

export function useSetMemory(seatId: string): UseMutationResult<MemoryChange, Error, MemoryInstructions> {
  const token = useAuth((s) => s.token);
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (memory: MemoryInstructions) =>
      (token ? setMemory(token, seatId, memory) : Promise.reject(new Error("signed out"))),
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: ORG_KEY });
    },
  });
}

export function useDraftMemory(seatId: string): UseMutationResult<MemoryDraftReply, Error, void> {
  const token = useAuth((s) => s.token);
  return useMutation({
    mutationFn: () => (token ? draftMemory(token, seatId) : Promise.reject(new Error("signed out"))),
  });
}
