// Chat over AG-UI (CRADLE-DECISIONS.md #112, #113): who a chat is with, and the
// shapes Cradle puts inside AG-UI's events. The protocol's own types come from
// `@ag-ui/client`.

import type { Interrupt, ResumeEntry } from "@ag-ui/client";
import type { ScreenDescription } from "./screen";

export type { Interrupt, ResumeEntry };

/** Who the person is talking to — one AG-UI endpoint each. */
export type ChatTarget =
  /** The person's own buddy: `POST /api/agui/buddy` (`buddy:chat`, CRADLE-DECISIONS.md #114).
   * With `screen`, it may consult the Screen Assistant about it (#115). */
  | { kind: "buddy"; screen?: ScreenDescription }
  /** One of the person's agent seats: `POST /api/agui/seat/{seatId}` (`org_agent:chat`). */
  | { kind: "seat"; seatId: string }
  /** The company's Screen Assistant about this screen: `POST /api/agui/screen`. */
  | { kind: "screen"; screen: ScreenDescription }
  /** The single-user starter's one agent: `POST /api/agui/agent`. */
  | { kind: "agent" };

/** `metadata` of an approval interrupt (`reason: "confirmation"`): the inbox item's
 * current proposal. The answer names `version`, as an inbox decision does. */
export interface ApprovalMetadata {
  kind: string;
  version: number;
  capability: string;
  /** null when `too_large`: past the server's cap, it is not sent to a card. */
  arguments: Record<string, unknown> | null;
  /** Too large to show here — decided in the inbox, never approved unseen. */
  too_large: boolean;
  reasons: string | null;
}

/** What the person answers to one interrupt. */
export type InterruptAnswer =
  | { decision: "approve" | "reject"; version: number; note?: string }
  | { answer: string }
  /** Not now: the item waits in the inbox. */
  | "later";
