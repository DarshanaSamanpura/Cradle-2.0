import type { ReactElement } from "react";
import { Alert, AlertDescription } from "./ui/Alert";
import { Button } from "./ui/Button";
import { refusalText } from "../lib/refusal";
import { isSeatRequired } from "../lib/seats";
import { cn } from "../lib/utils";

/**
 * Shows why a request failed, in the server's words. The one place a screen
 * renders an error — rules F3 and the refusal rules in
 * docs/guides/FRONTEND-CONFORMANCE.md:
 *
 * - 403, 409, 422: `detail` exactly as sent, never rephrased — it is written for
 *   a person ("cannot grant payroll:run: … beyond your reach").
 * - a plain "not permitted" names the capability that is missing.
 * - 404: only "Not found." — it also covers records outside the caller's reach,
 *   so the screen must not hint that something exists.
 * - `seat_required`: nothing — `SeatGate` offers the seat choice instead.
 * - anything that never reached the server: one fixed sentence.
 *
 * Renders nothing without an error, so it can sit permanently under a form.
 */
export function Refusal({ error, onDismiss, className }: RefusalProps): ReactElement | null {
  if (error == null || isSeatRequired(error)) return null;
  return (
    <Alert variant="destructive" className={cn("flex items-start justify-between gap-3", className)}>
      <AlertDescription className="min-w-0 break-words">{refusalText(error)}</AlertDescription>
      {onDismiss && (
        <Button type="button" variant="ghost" size="sm" onClick={onDismiss}>
          Dismiss
        </Button>
      )}
    </Alert>
  );
}

interface RefusalProps {
  /** A mutation's or query's error; nothing is rendered while it is null. */
  error: unknown;
  /** Shows a Dismiss button; leave out to keep the refusal until the next try. */
  onDismiss?: () => void;
  className?: string;
}
