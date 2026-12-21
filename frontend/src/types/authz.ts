// Shapes of the authorization framework's HTTP surface.
//
// DERIVED FROM docs/reference/AUTHORIZATION.md §6a — mirrors
// backend/agent/routes/authz_routes.py. Only the shapes every project needs
// live here; a project's own admin screens add theirs beside its pages.

/** One row condition, as the engine stores it: `{field, op, value}`. */
export interface Predicate {
  field: string;
  op: string;
  value: unknown;
}

/**
 * Rows of one resource the caller may see: every `all_of` predicate holds,
 * and — when `any_of` is non-empty — every predicate of at least one of its
 * alternatives does too.
 */
export interface RowFilter {
  any_of: Predicate[][];
  all_of: Predicate[];
}

/** `GET /api/me/entitlements` — what the signed-in principal may do. */
export interface Entitlements {
  principal_id: string;
  kind: "human" | "agent";
  acting_for: string;
  /** The position the caller acts in, or null; while set, its groups are theirs. */
  seat_id: string | null;
  tenant_id: string | null;
  /** Capability keys, `<resource>:<action>`. */
  capabilities: string[];
  /** Per resource, the columns hidden from the caller. */
  denied_columns: Record<string, string[]>;
  /** Per resource, the rows the caller is limited to. */
  row_filters: Record<string, RowFilter>;
}

// ── Administration (`/api/admin/*`) ─────────────────────────────────
// Response shapes of the template's own admin endpoints, for projects that
// build an admin UI (docs/guides/AUTHZ-FRONTEND.md). Mirrors
// backend/agent/services/authz_admin/.

export type RiskClass = "read" | "write" | "irreversible" | "external";

/**
 * A stored restriction. `row_predicate` is ONE condition: a second condition
 * is a second restriction on the same resource (all of them apply), and "a or
 * b" is one condition with `op: "in"`.
 */
export interface Restriction {
  id: string;
  resource: string;
  denied_columns: string[];
  row_predicate: Predicate | null;
}

/** `POST /api/admin/restrictions` body. */
export interface RestrictionCreate {
  scope: "group" | "principal";
  target_id: string;
  resource: string;
  denied_columns: string[];
  row_predicate: Predicate | null;
}

/** The operators `row_predicate.op` accepts (agent/authz/permissions.py). */
export const PREDICATE_OPS = [
  "eq", "ne", "lt", "lte", "gt", "gte", "in", "not_in", "is_null", "is_not_null",
] as const satisfies readonly string[];

/** `GET /api/admin/groups` item. */
export interface GroupSummary {
  id: string;
  name: string;
  description: string | null;
  members: number;
  /** Every capability it grants — explicit ones and what its patterns match now. */
  capabilities: string[];
  /** Live patterns ("*", "invoice:*"): they also cover capabilities added later. */
  patterns: string[];
}

export interface Member {
  id: string;
  /** A position is a principal too: a group bound to a seat lists it as a member. */
  kind: "human" | "agent" | "position";
  /** An agent has none of its own and carries its owner's; a position has none. */
  email: string | null;
  /** A position's title; null for people and agents. */
  title: string | null;
  owner_id: string | null;
}

/** `GET /api/admin/groups/{id}`. */
export interface GroupDetail {
  id: string;
  name: string;
  description: string | null;
  /** `pattern`: the live pattern it comes from, or null when granted explicitly. Revoke a
   *  pattern-covered capability by removing the pattern (`DELETE …/capabilities/{pattern}`). */
  capabilities: { key: string; retired: boolean; pattern: string | null }[];
  /** Live patterns ("*", "invoice:*"), added only by `make authz-grant`. */
  patterns: string[];
  members: Member[];
  restrictions: Restriction[];
}

/**
 * `GET /api/admin/principals?q=` item, in a `Page` (`lib/paging.ts`) with `total`; `q`
 * matches an email prefix or a word of a position's title. Without `q`, everyone,
 * a page at a time.
 */
export interface PrincipalSummary extends Member {
  groups: string[];
}

/** `GET /api/admin/invitations` item, and `POST`'s answer. */
export interface Invitation {
  id: string;
  email: string;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
}

/** `GET /api/admin/principals/{id}`. */
export interface PrincipalDetail extends Member {
  groups: { id: string; name: string }[];
  restrictions: Restriction[];
}

/** `GET /api/admin/capabilities` item. */
export interface CapabilitySummary {
  key: string;
  /** `tool` = declared under agent/toolkits/: assistants only. */
  kind: "service" | "tool";
  source: string;
  risk_class: RiskClass | null;
  description: string | null;
  retired: boolean;
}

export interface GrantingGroup {
  id: string;
  name: string;
  members: number;
  /** This group's restrictions on the capability's resource. */
  restrictions: Omit<Restriction, "resource">[];
}

export interface Declaration {
  entity: string | null;
  entity_from_result: string | null;
  audit_fields: string[];
  /** False: an agent's call always asks a person; no manager may pre-authorize it. */
  preauthorizable: boolean;
  /** Calls a model or an outside service; runs outside a transaction. */
  outside: boolean;
}

/** `GET /api/admin/capabilities/{key}`. */
export interface CapabilityDetail {
  key: string;
  resource: string;
  action: string;
  kind: "service" | "tool";
  module: string;
  function: string;
  risk_class: RiskClass | null;
  description: string | null;
  retired_at: string | null;
  /** Null once retired: the declaration went with the code. */
  declaration: Declaration | null;
  events: { key: string; description: string | null; retired: boolean }[];
  granted_by: GrantingGroup[];
  same_resource: { key: string; risk_class: RiskClass | null; retired: boolean }[];
}

/** `GET /api/admin/events` item. */
export interface EventSummary {
  key: string;
  capability: string | null;
  description: string | null;
  retired: boolean;
}

/** `GET /api/admin/events/{key}`. */
export interface EventDetail {
  key: string;
  resource: string;
  action: string;
  outcome: "succeeded" | "failed";
  description: string | null;
  retired: boolean;
  source: { key: string; kind: "service" | "tool"; risk_class: RiskClass | null; retired: boolean } | null;
  declaration: Declaration | null;
  /** Who MAY subscribe; subscriptions themselves live in code. */
  subscribable_by: GrantingGroup[];
  paired: string[];
}

export interface ToolParameter {
  name: string;
  type: string | null;
  description: string | null;
  required: boolean;
}

/** `GET /api/admin/tools` item. */
export interface Tool {
  name: string;
  description: string;
  /** `hippodb-agent-sdk <version>` for the SDK's memory tools, else `project`. */
  source: string;
  always_on: boolean;
  parameters: ToolParameter[];
  /** The capability behind it; null only for memory tools (make audit Task 9f). */
  capability: string | null;
  surfaced_by: { concept: string; weight: number }[];
}
