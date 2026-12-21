// Shapes of the process views — the map, a case, and the bottlenecks.
//
// DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §9 — mirrors
// backend/agent/routes/process_routes.py and backend/agent/services/process/.
// Each covers the caller's part of the chart: their seat and everything below.

import type { ItemKind, ItemState } from "./inbox";
import type { AgentLayer, SeatType } from "./org";

export interface MapNode {
  id: string;
  title: string;
  seat_type: SeatType;
  layer: AgentLayer;
  reports_to: string | null;
  vacant: boolean;
}

/** An edge's `from` is this when the event comes from outside the caller's part of the chart. */
export const OUTSIDE = "outside";

/**
 * How work moves. `event`: a subscription wakes `to`, labelled with its filter's
 * approved sentence (null when unfiltered). `escalation`: an agent seat asks
 * the seat above. `limit`: a delegation's condition, labelled with its sentence.
 * `confirm`: a capability a person must confirm.
 */
export type MapEdge =
  | { from: string; to: string; kind: "event"; event: string; label: string | null }
  | { from: string; to: string; kind: "escalation"; label: string }
  | { from: string; to: string; kind: "limit" | "confirm"; capability: string; label: string };

/** `GET /api/process/map` — computed per request from what actually runs. */
export interface ProcessMap {
  nodes: MapNode[];
  edges: MapEdge[];
}

/**
 * A case reference, `<resource>:<id>`. On a record the viewer cannot read it
 * comes back as `<resource>:(not visible to you)` — show it as is.
 */
export type CaseReference = string;

export interface CaseStep {
  case: CaseReference;
  related: CaseReference[];
  capability: string;
  /** The acting seat's title; null when the actor held no seat. */
  seat: string | null;
  actor_kind: "human" | "agent";
  /** Set when the step ran from an inbox approval. */
  item_id: string | null;
  approval_message: number | null;
  /** Set when an agent's call ran without asking, under a pre-approval rule (#95). */
  preapproved_by: { rule: string; set_by: string | null } | null;
  at: string;
}

export interface CaseRefusal {
  occurred_at: string;
  capability: string;
  actor_kind: "human" | "agent";
  failure: string | null;
}

export interface CaseItem {
  id: string;
  kind: ItemKind;
  title: string;
  state: ItemState;
  /** The title of the seat the item is addressed to. */
  waiting_on: string;
  deadline: string;
  overdue: boolean;
}

/** `GET /api/process/cases/{case}`. A case the viewer may not read is a 404. */
export interface Case {
  case: CaseReference;
  history: CaseStep[];
  refusals: CaseRefusal[];
  items: CaseItem[];
  /** Seats on the case: running now (`waiting` null, `since` = claimed), or done with
   *  their part and waiting — on a person (`waiting_item`, open in the inbox) or on
   *  someone outside until `waiting_until`, `since` = when the run ended. */
  working_now: {
    seat: string;
    since: string;
    waiting: "person" | "outside" | null;
    waiting_item: string | null;
    waiting_until: string | null;
    waiting_reason: string | null;
  }[];
  where: { last_step: string | null; waiting_on: string[] };
}

export interface PileLoad {
  seat: string;
  pile: string;
  /** Null when the pile is not declared or failed to count. Counted up to 100. */
  waiting: number | null;
  /** More than `waiting` are waiting. */
  more: boolean;
  /** Waiting longer than the subscription allows; null when it sets no limit. */
  stuck: number | null;
  oldest: string | null;
}

/** `GET /api/process/bottlenecks`. */
export interface Bottlenecks {
  piles: PileLoad[];
  /** Open items per seat (by title) and kind. */
  items: { title: string; kind: ItemKind; open: number; overdue: number }[];
}
