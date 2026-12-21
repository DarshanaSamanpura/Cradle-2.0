// Shapes of the organization chart, seats and agent seats.
//
// DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §2–§4 — mirrors
// backend/agent/routes/{seat,org_chart,agent_seat}_routes.py and the services
// under backend/agent/services/{org_chart,agent_seats}/. Timestamps are ISO
// 8601 strings. A project's own screens add their shapes beside their pages.

import type { RiskClass } from "./authz";

export type SeatType = "human" | "agent";
/** Where an agent sits (CRADLE-DECISIONS.md #61): a label for screens, not a rule.
 *  Human seats are always "business". */
export type AgentLayer = "business" | "system";

/** One of the seats the caller holds. */
export interface SeatRef {
  id: string;
  title: string;
}

/** `GET /api/me/seats`. `chosen` is null until a seat is chosen (or only one is held). */
export interface MySeats {
  seats: SeatRef[];
  chosen: string | null;
}

/** `POST /api/me/seat` — a new token acting in `seat_id`. */
export interface SeatChoice {
  seat_id: string;
  token: string;
}

// ── The chart (`/api/org/chart`, `/api/org/positions`) ──────────────

export interface Holder {
  id: string;
  kind: "human" | "agent";
  /** Null for an agent holder. */
  email: string | null;
  since: string;
}

/** One position. The chart is a flat list: draw the tree from `reports_to`. */
export interface Position {
  id: string;
  title: string;
  description: string | null;
  /** `<template>@<version>:<key>` when imported from a template. */
  template_ref: string | null;
  /** Null only for the tenant's one root. */
  reports_to: string | null;
  retired_at: string | null;
  seat_type: SeatType;
  layer: AgentLayer;
  /** The company's one System Administrator — who runs the system (CRADLE-DECISIONS.md #98). */
  system_administrator: boolean;
  holders: Holder[];
  /** A human seat with no holder. */
  vacant: boolean;
  /** For a vacant seat: the nearest occupied seat above, where its inbox items show. */
  items_go_to: { id: string; title: string } | null;
}

/** `POST /api/org/positions` (201) and `PATCH /api/org/positions/{id}`. */
export interface PositionChange {
  id: string;
  title?: string;
  reports_to?: string | null;
}

// ── Templates (`/api/org/templates*`) ───────────────────────────────

export interface TemplateSummary {
  key: string;
  name: string;
  version: number;
  description: string;
  /** Counts, in the list. */
  positions: number;
  agent_seats: number;
}

export interface TemplatePosition {
  key: string;
  title: string;
  description: string;
  reports_to: string | null;
  seat_type: SeatType;
  /** An agent seat's work pattern; null for a human seat. */
  pattern: string | null;
  layer: AgentLayer;
  /** The template's one System Administrator, marked on the chart at import. */
  system_administrator: boolean;
  responsibilities: string[];
  /** Group names to map to the project's own groups — never capabilities. */
  suggested_groups: string[];
}

export interface Template {
  key: string;
  name: string;
  version: number;
  description: string;
  positions: TemplatePosition[];
}

/** `POST /api/org/templates/{key}/import` (201). */
export interface TemplateImport {
  /** `<key>@<version>`. */
  template: string;
  branch: string;
  created: {
    key: string;
    id: string;
    title: string;
    seat_type: SeatType;
    suggested_groups: string[];
  }[];
  /** The key of the position marked System Administrator by this import; null when the
   * company already had one, or the branch did not include it. */
  system_administrator: string | null;
}

// ── Agent seats (`/api/org/agents*`) ────────────────────────────────

/** A limit on one delegated capability: CEL, and the sentence a person approved. */
export interface Limit {
  condition: string;
  description: string;
}

export type BudgetPeriod = "day" | "week" | "month";

export interface Budget {
  metric: string;
  period: BudgetPeriod;
  cap: number;
  /** Fraction of `cap` at which the owner is warned, e.g. 0.8. */
  warn_at: number;
  spent: number;
}

export interface Subscription {
  event_key: string;
  filter: string | null;
  /** The approved sentence; always present with a filter. Show this, not `filter`. */
  filter_description: string | null;
  pile: string | null;
  stuck_after_hours: number | null;
}

export interface Pile {
  name: string;
  description: string | null;
}

/** `GET /api/org/agents` item, in a `Page` — the agent seats the caller manages. */
export interface AgentSeat {
  id: string;
  title: string;
  reports_to: string;
  /** The agent principal holding the seat. */
  agent_id: string | null;
  fabric_name: string;
  layer: AgentLayer;
  /** Its job — the standing instruction its model works from; null until set. */
  description: string | null;
  /** What it keeps in memory and how; null until agreed (CRADLE-DECISIONS.md #106). */
  memory: MemoryInstructions | null;
  delegated: string[];
  /** Per delegated capability that has one. */
  limits: Record<string, Limit>;
  /** Stopped, on its own or with its tenant (#92). */
  stopped: boolean;
}

/** `GET /api/org/agents/{id}` — everything the seat page shows. */
export interface AgentSeatDetail extends AgentSeat {
  budgets: Budget[];
  /** The seat's own choice at its `tokens` cap; null follows the application (#90). */
  compute_at_cap: ComputeAtCap | null;
  /** What applies at its `tokens` cap now. */
  compute_at_cap_effective: ComputeAtCap;
  /** Why it may not work now; null while it may (#92). Its own stop is shown first. */
  stop: AgentStop | null;
  subscriptions: Subscription[];
  /** Event keys the seat could subscribe to now; `subscribe` still checks again. */
  subscribable: string[];
  piles: Pile[];
  /** What the seat can actually do now — delegated, narrowed by the seat above. */
  effective: string[];
  /** What the seat above could still delegate. */
  delegable: string[];
  /** Plain words for each event in `subscribable` and `subscriptions`. */
  event_descriptions: Record<string, string>;
  /** External capabilities it may use without asking: null for always, or the rule
   * it must meet (CRADLE-DECISIONS.md #95). */
  preauthorized: Record<string, PreapprovalRule | null>;
  /** For each delegated capability: its risk class (null: unclassified, always asks)
   * and whether it may be pre-approved — only then offer a rule (#95). */
  asking: Record<string, { risk_class: RiskClass | null; preauthorizable: boolean }>;
}

/** `GET /api/org/agents/{id}/corrections` — one thing a person changed in the
 * seat's proposal before approving it (CRADLE-DECISIONS.md #96). */
export interface AgentCorrection {
  id: string;
  item_id: string;
  capability: string;
  case_ref: string | null;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  /** The argument names that changed; "(capability)" when another capability ran. */
  changed: string[];
  note: string | null;
  /** The corrector's email. */
  corrected_by: string | null;
  created_at: string;
  teach: boolean;
  taught_at: string | null;
  withdrawn_at: string | null;
}

/** When an agent seat may make an external call without asking (#95). */
export interface PreapprovalRule {
  when: string;
  description: string;
  /** Who set it — their email; null when it cannot be resolved. */
  set_by: string | null;
}

/** `POST /api/org/agents` (201). */
export interface AgentSeatCreated {
  id: string;
  title: string;
  reports_to: string;
  agent_id: string;
  fabric_name: string;
  layer: AgentLayer;
  description: string | null;
}

/** `PUT /api/org/agents/{id}/description` — an empty string clears it (null back). */
export interface DescriptionChange {
  id: string;
  description: string | null;
}

/**
 * An agent seat's memory instructions, agreed with its manager
 * (CRADLE-DECISIONS.md #106): four parts of plain text, up to 2,000 characters
 * each. The agent reads them on every turn under "What you remember".
 */
export interface MemoryInstructions {
  /** What is worth keeping for its work: patterns, habits, what was decided. */
  remember: string;
  /** What it must re-read from the records instead, and personal details it never keeps. */
  never_remember: string;
  /** Which kinds of thing to link what it keeps to, and when. */
  link_to: string;
  /** What to recall before which piece of work. */
  look_first: string;
}

/** `PUT /api/org/agents/{id}/memory` (`org_agent:set_memory`) — all four parts
 * empty clears them (null back). */
export interface MemoryChange {
  id: string;
  memory: MemoryInstructions | null;
}

/** A drafted set of memory instructions: the four parts, the declared kinds of
 * thing `link_to` names (`links`), and kinds it would need that the project has not
 * declared (`missing`) — tell the developer, never the agent. */
export interface MemoryDraft extends MemoryInstructions {
  links: string[];
  missing: string[];
}

/**
 * `POST /api/org/agents/{id}/memory/draft` (`org_agent:draft_memory`): the setup
 * assistant's draft, saved nowhere — `draft` is null when it offered none, and
 * `text` says why. A 409 with `code: "assistant_not_installed"` means none is
 * installed: the person writes them by hand.
 */
export interface MemoryDraftReply {
  id: string;
  draft: MemoryDraft | null;
  text: string;
}

/** `GET /api/org/agents/{id}/schedules` item; `POST` and `PATCH` answer with one. */
export interface Schedule {
  id: string;
  seat_id: string;
  /** What the agent does when it runs, in the words of whoever set it up. */
  instruction: string;
  /** RFC 5545 rule, e.g. `FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;BYMINUTE=0` — or null for a one-off. */
  rrule: string | null;
  /** A one-off's moment (UTC ISO), or null for a rule. */
  at: string | null;
  /** IANA time zone the schedule is read in. */
  timezone: string;
  /** A short label ("every week on Monday at 08:00 (Asia/Colombo)") — beside `next_runs`, never instead. */
  description: string;
  /** The next three runs (UTC ISO); empty once a one-off has run or a rule is spent. */
  next_runs: string[];
  /** The same runs in the schedule's `timezone`, with its offset (CRADLE-DECISIONS.md #74). */
  next_runs_local: string[];
  last_run_at: string | null;
  created_by: string;
}

/** `POST /api/org/agents/{id}/schedules` — exactly one of `rrule` and `at`. */
export interface ScheduleInput {
  instruction: string;
  rrule?: string | null;
  /** ISO 8601; without an offset it is wall-clock time in `timezone`. */
  at?: string | null;
  /** Defaults to the server's `SCHEDULE_DEFAULT_TIMEZONE`. */
  timezone?: string | null;
}

/** `PATCH /api/org/agents/{id}/schedules/{schedule_id}` — a new `rrule` or `at` replaces the old. */
export interface ScheduleChanges {
  instruction?: string;
  rrule?: string;
  at?: string;
  timezone?: string;
}

/**
 * `GET /api/org/agents/{id}/briefing` (`org_agent:read_briefing`): what the agent
 * reads about itself on every turn, word for word — plain text, `- ` list lines
 * (CRADLE-DECISIONS.md #86, #87).
 */
export interface AgentSeatBriefing {
  /** What it may do: its tools, their limits, what asks first, what it cannot see, budgets. */
  authority: string;
  /** What it is waiting on: open items it raised, outside waits, its schedules. */
  open_loops: string;
  /** What people corrected: its five newest lessons (CRADLE-DECISIONS.md #97). */
  lessons: string;
  /** Its memory instructions as it reads them, or the line saying none are agreed (#106). */
  memory: string;
}

/** Why an agent seat may not work now (CRADLE-DECISIONS.md #92). */
export interface AgentStop {
  /** Its own stop, or every agent in its tenant. */
  scope: "seat" | "tenant";
  reason: string;
  /** Who stopped it; null when Cradle did (the event limit, #93). */
  by: string | null;
  at: string;
}

/** `POST /api/org/agents/{id}/stop` and `POST /api/org/tenant/agents/stop`. */
export interface StopBody {
  reason: string;
}

/** `POST /api/org/agents/{id}/dry-run` — would the seat's agent be allowed this call
 * now? Nothing is done (CRADLE-DECISIONS.md #94). */
export interface DryRunBody {
  capability: string;
  arguments: Record<string, unknown>;
}

export type DryRunVerdictKind = "allowed" | "needs_approval" | "refused" | "stopped";

export type DryRunReasonKind =
  | "rule"
  | "risk"
  | "limit"
  | "budget"
  | "compute"
  | "rate"
  | "stopped"
  | "not_delegated";

export interface DryRunReason {
  kind: DryRunReasonKind;
  detail: string;
  /** `risk`: why a person confirms it — irreversible, unclassified, or external and not pre-authorized. */
  risk?: string;
  limit?: { description: string; expression: string };
  /** `rule`: the pre-approval rule that lets it run without asking (#95). */
  rule?: { description: string; expression: string };
  budget?: { metric: string; period: string; cap: number };
  stop?: AgentStop;
}

export interface DryRunVerdict {
  verdict: DryRunVerdictKind;
  reason: DryRunReason | null;
  /** For `needs_approval`: the seat the item would show at, and who holds it. */
  approver: { seat_id: string; title: string; holder: string | null } | null;
}

/** What an agent seat does at its `tokens` (compute) budget's cap (CRADLE-DECISIONS.md #90). */
export type ComputeAtCap = "stop" | "measure";

/** `PUT /api/org/agents/{id}/compute-at-cap` (`org_agent:set_compute_policy`); null follows the application. */
export interface ComputeAtCapBody {
  at_cap: ComputeAtCap | null;
}

/** What woke a run (CRADLE-DECISIONS.md #89). */
export type RunTrigger = "event" | "schedule" | "sweep" | "chat";
/** How a run ended; `refused` when a stage B switch turned it away. */
export type RunOutcome = "done" | "failed" | "timed_out" | "refused";

/** What a run, or a day's runs, used. */
export interface RunUsage {
  llm_rounds: number;
  tokens_in: number;
  tokens_out: number;
  tool_calls: number;
  /** Calls to a capability that is not a read. */
  writes: number;
}

/** One day and trigger in `GET /api/org/agents/{id}/activity?days=` (`org_agent:read_activity`). */
export interface AgentActivityDay extends RunUsage {
  /** The organization's day, `YYYY-MM-DD`. */
  day: string;
  trigger: RunTrigger;
  runs: number;
  failed: number;
  timed_out: number;
  refused: number;
}

export interface AgentSeatActivity {
  seat_id: string;
  days: number;
  since: string;
  /** Newest day first. */
  by_day: AgentActivityDay[];
  /** Chat runs by who asked, most tokens first — a shared seat's use per person
   * (the Screen Assistant, CRADLE-DECISIONS.md #99). */
  by_person: { person: string; email: string | null; runs: number; tokens_in: number;
    tokens_out: number }[];
}

/** One run in `GET /api/org/agents/{id}/runs` (`org_agent:list_runs`), a `Page` of these. */
export interface AgentRun extends RunUsage {
  id: string;
  trigger: RunTrigger;
  event_key: string | null;
  case_ref: string | null;
  correlation_id: string | null;
  started_at: string;
  finished_at: string | null;
  /** Null while the run is going. */
  outcome: RunOutcome | null;
  refused_why: string | null;
}

/** `GET /api/org/agents/{id}/move-preview?reports_to=`. */
export interface MovePreview {
  id: string;
  reports_to: string;
  /** Delegations the new seat above cannot cover — revoked by the move. */
  would_lose: string[];
}

/** `POST /api/org/agents/{id}/move`. */
export interface MoveResult {
  id: string;
  reports_to: string;
  lost: string[];
}

/** `PUT`/`DELETE /api/org/agents/{id}/delegations/{capability}/condition`. */
export interface ConditionChange {
  seat_id: string;
  capability: string;
  condition: string | null;
  description: string | null;
}

/** `PUT /api/org/agents/{id}/delegations/{capability}/preauthorized` — the body.
 * `when` and `when_description` set a rule (#95); leave both out for "always". */
export interface PreauthorizedBody {
  preauthorized: boolean;
  when?: string | null;
  when_description?: string | null;
}

/** `PUT /api/org/agents/{id}/delegations/{capability}/preauthorized`. */
export interface PreauthorizedChange {
  seat_id: string;
  capability: string;
  preauthorized: boolean;
  when: string | null;
  when_description: string | null;
}

/** `PUT /api/org/agents/{id}/budgets/{metric}/{period}`; `cap: null` removes it. */
export interface BudgetChange {
  seat_id: string;
  metric: string;
  period: BudgetPeriod;
  cap: number | null;
  warn_at: number;
}

/** `PUT /api/org/agents/{id}/deadline`. */
export interface DeadlineChange {
  id: string;
  item_deadline_hours: number;
}

/** `POST /api/org/agents/{id}/subscriptions` (201). */
export interface SubscriptionCreated extends Subscription {
  id: string;
  seat_id: string;
}

/** `GET /api/org/spend?period=` — the caller's agent seats, those with spend this period. */
export interface Spend {
  period: BudgetPeriod;
  seats: {
    id: string;
    title: string;
    /** Per metric: spent this period, and the cap if a budget is set. */
    spent: Record<string, { amount: number; cap: number | null }>;
  }[];
  /** Per metric, across the seats. */
  totals: Record<string, number>;
}

// ── Setting up an agent seat by conversation ────────────────────────
// The setup assistant proposes; the person applies each proposal through the
// endpoints above (delegations, condition, preauthorized, subscriptions,
// budgets, deadline). See docs/reference/VIRTUAL-EMPLOYEES.md §4.

/** `GET /api/org/setup-assistant`. When false, use the seat page instead. */
export interface SetupAssistantStatus {
  installed: boolean;
}

/** One message; the client sends the whole conversation back each turn. */
export interface SetupTurn {
  speaker: "person" | "assistant";
  text: string;
}

/** A change the assistant proposes — already checked against what the seat could be given. */
export type SetupProposal =
  | { kind: "delegate" | "revoke"; capabilities: string[] }
  | { kind: "limit"; capability: string; condition: string | null; description: string | null }
  | { kind: "ask_first"; capability: string; ask: boolean }
  | {
      kind: "subscribe";
      event_key: string;
      filter: string | null;
      filter_description: string | null;
      pile: string | null;
      stuck_after_hours: number | null;
    }
  | { kind: "unsubscribe"; event_key: string }
  | { kind: "budget"; metric: string; period: BudgetPeriod; cap: number | null; warn_at: number }
  | { kind: "deadline"; hours: number }
  | { kind: "describe"; description: string }
  | ({ kind: "memory" } & MemoryDraft);

/**
 * `POST /api/org/agents/{id}/conversation` with `{turns}`. A 409 with
 * `code: "assistant_not_installed"` means no assistant is installed.
 */
export interface SetupReply {
  text: string;
  suggestions: string[];
  proposal: SetupProposal | null;
}

/**
 * `GET /api/org/people?q=` item, in a `Page` — a person the caller could appoint
 * (`org_holder:find`): their email and the positions they hold, never their groups.
 * The Appoint dialog uses this, not `/api/admin/principals`.
 */
export interface Person {
  id: string;
  email: string;
  positions: string[];
}
