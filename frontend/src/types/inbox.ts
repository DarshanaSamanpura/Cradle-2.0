// Shapes of the inbox — what an agent may not settle alone, addressed to a seat.
//
// DERIVED FROM docs/reference/INBOX.md — mirrors
// backend/agent/routes/inbox_routes.py and backend/agent/services/inbox/.
// Timestamps are ISO 8601 strings.

export type ItemKind =
  | "beyond_limits"
  | "confirmation"
  | "question"
  | "budget"
  | "vacancy"
  | "stuck"
  /** An agent reporting something missing in its world (CRADLE-DECISIONS.md #88). */
  | "gap";

export type ItemState = "open" | "approved" | "rejected" | "taken_over" | "cancelled";

/** `GET /api/inbox?state=` — open by default, `state=all` for every state; most urgent first. */
export interface ItemSummary {
  id: string;
  kind: ItemKind;
  title: string;
  /** `<resource>:<id>` — open it with `GET /api/process/cases/{case_ref}`. */
  case_ref: string | null;
  state: ItemState;
  deadline: string;
  created_at: string;
  /** The raising agent seat's title, and its id; null for a vacancy item. */
  raised_by_seat: string | null;
  raised_by_seat_id: string | null;
  /** The seat the item waits on — the caller's, or a vacant one beneath it they cover. */
  addressed_to: string;
  addressed_to_id: string;
  /** The current proposal version; null when the item proposes nothing. */
  version: number | null;
  /** How often it was raised: a gap reported again is counted, not repeated. 1 otherwise. */
  times_raised: number;
  /** A gap's declared topic; null for every other kind and for an undeclared gap. */
  topic: string | null;
}

/**
 * The exact call the agent proposes. Versions are immutable: a revision is a
 * new version, and approving binds to the version the person saw.
 */
export interface Proposal {
  version: number;
  capability: string;
  arguments: Record<string, unknown>;
  /** False when it cannot run from the inbox — take the item over instead. */
  executable: boolean;
  reasons: string | null;
  proposed_by: string | null;
  created_at: string;
  /** Whether a correction of it would be taught; false for one-off capabilities —
   * hide "Teach the agent this" then (CRADLE-DECISIONS.md #96). */
  learns?: boolean;
}

export interface ItemMessage {
  seq: number;
  author_kind: "person" | "agent" | "system";
  author_id: string | null;
  body: string;
  /** The proposal version the author was looking at. */
  version_seen: number | null;
  created_at: string;
}

export interface Execution {
  version: number;
  executed_by: string;
  outcome: "succeeded" | "failed";
  failure: string | null;
  result: unknown;
  executed_at: string;
}

/** From the audit log, not the agent's own account. */
export interface AgentAction {
  occurred_at: string;
  capability: string;
  outcome: "succeeded" | "failed";
  actor_id: string;
  actor_kind: "human" | "agent";
  failure: string | null;
}

/** `GET /api/inbox/{id}` — an item as a conversation. */
export interface Item extends ItemSummary {
  proposals: Proposal[];
  messages: ItemMessage[];
  executions: Execution[];
  /**
   * Set while an approved outside call (an email, a model) runs, after the
   * decision committed. Still set long after means it never reported back: it
   * may or may not have happened, so the item can only be taken over or rejected.
   */
  running_since?: string | null;
  what_the_agent_did: AgentAction[];
  /** What the person changed before approving, once the approval ran (#96); null otherwise. */
  correction?: ItemCorrection | null;
}

/** An item's correction: the fields changed, and whether the agent is taught it. */
export interface ItemCorrection {
  id: string;
  changed: string[];
  teach: boolean;
  taught_at: string | null;
  withdrawn_at: string | null;
}

export type Decision = "approve" | "correct" | "reject" | "take_over";

/** `POST /api/inbox/{id}/decision` body. `version` is the one on screen. */
export interface DecisionBody {
  decision: Decision;
  version?: number;
  /** For `correct`: the arguments of the new version, run as the person. */
  arguments?: Record<string, unknown>;
  note?: string;
  /** Teach the agent what you corrected (default true); false for a one-off (#96). */
  teach?: boolean;
}

/**
 * `POST /api/inbox/{id}/decision`. An approval the person cannot carry out
 * themselves stays open and goes up (`escalated`); a failed run stays open
 * with its `failure`.
 */
export interface DecisionResult {
  id: string;
  state: ItemState;
  version?: number;
  result?: unknown;
  failure?: string;
  escalated?: boolean;
}

/**
 * `POST /api/inbox/{id}/messages` (201). `verdict` is null when no approval
 * classifier is installed — then a message is only ever said, never acted on.
 * `stale`: it approved an older version than the current one, so nothing ran.
 */
export interface MessageResult extends Partial<Omit<DecisionResult, "id">> {
  seq: number;
  verdict: "approve" | "reject" | "neither" | null;
  state: ItemState;
  stale?: boolean;
}
